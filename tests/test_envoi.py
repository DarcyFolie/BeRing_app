"""Ce qui part vers un membre : fenêtre de 24 h, accord pour un modèle, journal, refus de Meta."""
from __future__ import annotations

import asyncio
import dataclasses
import time
import uuid

import httpx
import pytest
from sqlalchemy import select

from bering.core.temps import maintenant
from bering.db.models import ConsentKind, Direction, Member, MemberStatus, Message, MessageStatus
from bering.services import envoi, membres
from bering.whatsapp import client as wa
from bering.whatsapp.client import ClientWhatsApp, ErreurWhatsApp
from tests.conftest import NUMERO, echu, membre, statuts_livres, taches_en_attente


async def _sortants(ctx) -> list[Message]:
    async with ctx.sessions() as session:
        return list((await session.execute(
            select(Message).where(Message.direction == Direction.OUT)
            .order_by(Message.created_at))).scalars())


async def test_message_libre_dans_la_fenetre(ctx, app):
    m = await membre(ctx)
    envoye = await envoi.envoyer_texte(ctx, m.id, "Bonjour Camille")
    await statuts_livres()
    [message] = await _sortants(ctx)
    assert message.wa_message_id == envoye.wamids[0]
    assert (message.body, message.status) == ("Bonjour Camille", MessageStatus.READ)


async def test_hors_fenetre_rien_ne_part(ctx, app):
    m = await membre(ctx, dans_la_fenetre=False)
    with pytest.raises(envoi.HorsFenetre):
        await envoi.envoyer_texte(ctx, m.id, "Bonjour")
    assert await _sortants(ctx) == []


async def test_texte_long_en_plusieurs_messages(ctx, app):
    m = await membre(ctx)
    envoye = await envoi.envoyer_texte(ctx, m.id, ("Une phrase. " * 400).strip())
    assert len(envoye.wamids) == 2
    assert all(len(x.body) <= wa.LONGUEUR_MAX for x in await _sortants(ctx))


async def test_membre_supprime_jamais_contacte(ctx, app):
    m = await membre(ctx, status=MemberStatus.DELETED)
    with pytest.raises(envoi.EnvoiImpossible):
        await envoi.envoyer_texte(ctx, m.id, "Bonjour")
    with pytest.raises(envoi.EnvoiImpossible):
        await envoi.envoyer_texte(ctx, uuid.uuid4(), "Bonjour")


async def test_modele_exige_un_accord_ou_un_premier_message(ctx, app):
    m = await membre(ctx, dans_la_fenetre=False)
    with pytest.raises(envoi.EnvoiImpossible, match="accord"):
        await envoi.envoyer_modele(ctx, m.id, "hello_world", "en_US")

    async with ctx.sessions() as session:
        await membres.consentir(session, m.id, ConsentKind.WHATSAPP_CONTACT,
                                accorde=True, version="v1", source="test")
        await session.commit()
    envoye = await envoi.envoyer_modele(ctx, m.id, "hello_world", "en_US")
    [message] = await _sortants(ctx)
    assert (message.kind, message.body, message.wa_message_id) == (
        "template", "[modèle hello_world]", envoye.wamids[0])
    assert message.payload["modele"] == "hello_world"


async def test_modele_permis_a_qui_nous_a_ecrit(ctx, app):
    m = await membre(ctx, dans_la_fenetre=False)
    async with ctx.sessions() as session:
        session.add(Message(id=uuid.uuid4(), member_id=m.id, direction=Direction.IN,
                            kind="text", body="Bonjour", status=MessageStatus.DONE))
        await session.commit()
    assert (await envoi.envoyer_modele(ctx, m.id, "hello_world", "en_US")).wamids


async def test_refus_de_meta_garde_son_code(ctx, app):
    """La base croit la fenêtre ouverte, Meta non (131047) : rien n'est retenté."""
    m = await membre(ctx)
    from bering.whatsapp import simulateur
    simulateur._ENTRANTS.clear()
    with pytest.raises(ErreurWhatsApp) as refus:
        await envoi.envoyer_texte(ctx, m.id, "Bonjour")
    assert (refus.value.code, refus.value.passagere) == (wa.HORS_FENETRE, False)
    [message] = await _sortants(ctx)
    assert (message.status, message.error_code) == (MessageStatus.UNDELIVERED, wa.HORS_FENETRE)


async def test_jeton_revoque(ctx, app):
    m = await membre(ctx)
    ctx.whatsapp = ClientWhatsApp(dataclasses.replace(ctx.whatsapp.config, jeton="revoque"),
                                  http=ctx.whatsapp._http)
    with pytest.raises(ErreurWhatsApp) as refus:
        await envoi.envoyer_texte(ctx, m.id, "Bonjour")
    assert refus.value.code == wa.JETON_INVALIDE and not refus.value.passagere


# ── Le transport seul : ce qu'on réessaie, ce qu'on ne réessaie pas ──────────

def _client(reponses: list, monkeypatch) -> tuple[ClientWhatsApp, list]:
    monkeypatch.setattr(wa, "ATTENTES", (0, 0))
    appels: list[httpx.Request] = []

    def repondre(requete: httpx.Request) -> httpx.Response:
        appels.append(requete)
        suivante = reponses.pop(0)
        if isinstance(suivante, Exception):
            raise suivante
        return suivante

    config = wa.ConfigWhatsApp("jeton", "pnid", "secret", "verif", "https://graph.facebook.com",
                               "v26.0")
    return ClientWhatsApp(config, http=httpx.AsyncClient(transport=httpx.MockTransport(repondre))), appels


def _ok() -> httpx.Response:
    return httpx.Response(200, json={"messages": [{"id": "wamid.OK"}]})


def _refus(code: int, statut: int = 400) -> httpx.Response:
    return httpx.Response(statut, json={"error": {"code": code, "message": "refus"}})


async def test_panne_passagere_reessayee(monkeypatch):
    client, appels = _client([_refus(131000, 500), _refus(130429, 429), _ok()], monkeypatch)
    assert await client.envoyer_texte("32470123456", "Bonjour") == "wamid.OK"
    assert len(appels) == 3
    assert appels[0].headers["Authorization"] == "Bearer jeton"
    assert appels[0].url.path == "/v26.0/pnid/messages"


async def test_refus_definitif_pas_reessaye(monkeypatch):
    client, appels = _client([_refus(131026)], monkeypatch)
    with pytest.raises(ErreurWhatsApp) as refus:
        await client.envoyer_texte("32470123456", "Bonjour")
    assert (refus.value.code, refus.value.passagere, len(appels)) == (131026, False, 1)


async def test_reponse_perdue_jamais_reessayee(monkeypatch):
    """Meta a peut-être envoyé : réessayer, c'est risquer un doublon."""
    client, appels = _client([httpx.ReadTimeout("lent")], monkeypatch)
    with pytest.raises(ErreurWhatsApp) as refus:
        await client.envoyer_texte("32470123456", "Bonjour")
    assert refus.value.peut_etre_parti and not refus.value.passagere and len(appels) == 1


async def test_connexion_refusee_reessayee_puis_rendue(monkeypatch):
    client, appels = _client([httpx.ConnectError("refus")] * 3, monkeypatch)
    with pytest.raises(ErreurWhatsApp) as refus:
        await client.envoyer_texte("32470123456", "Bonjour")
    assert refus.value.passagere and len(appels) == 3


async def test_reponse_peut_etre_partie_reste_a_envoyer(ctx, app, monkeypatch):
    m = await membre(ctx)

    async def perdue(*_args, **_kwargs):
        raise ErreurWhatsApp("réponse perdue", peut_etre_parti=True)

    monkeypatch.setattr(ctx.whatsapp, "envoyer_texte", perdue)
    with pytest.raises(ErreurWhatsApp):
        await envoi.envoyer_texte(ctx, m.id, "Bonjour")
    [message] = await _sortants(ctx)
    assert message.status == MessageStatus.PENDING and "perdue" in message.error_title


# ── La boîte d'envoi : déposé avec la décision, envoyé ensuite ───────────────

async def _deposer(ctx, membre_id, *messages) -> None:
    async with ctx.sessions() as session:
        for message in messages:
            texte, boutons = message if isinstance(message, tuple) else (message, None)
            envoi.deposer(session, membre_id, texte, boutons)
        await session.commit()


def _corps(numero: str = NUMERO) -> list[str]:
    from bering.whatsapp import simulateur
    sortie = []
    for x in simulateur.ENVOYES:
        if x["to"] != numero:
            continue
        corps = x["corps"]
        sortie.append(corps.get("text", {}).get("body")
                      or corps.get("interactive", {}).get("body", {}).get("text")
                      or corps.get("template", {}).get("name"))
    return sortie


async def test_boite_envoyee_dans_l_ordre(ctx, app):
    m = await membre(ctx)
    await _deposer(ctx, m.id, "Un", ("Deux ?", [("x:oui", "Oui"), ("x:non", "Non")]), "Trois")
    assert await envoi.vider_boite(ctx, m.id) == 3
    assert _corps() == ["Un", "Deux ?", "Trois"]
    await statuts_livres()
    lignes = await _sortants(ctx)
    assert {(x.status, x.error_title) for x in lignes} == {(MessageStatus.READ, None)}
    assert lignes[1].kind == "interactive" and lignes[1].payload["boutons"][0]["id"] == "x:oui"
    assert await envoi.vider_boite(ctx, m.id) == 0          # rien ne repart


async def test_boite_hors_fenetre_attend_et_invite_une_fois(ctx, app, monkeypatch):
    m = await membre(ctx, dans_la_fenetre=False)
    async with ctx.sessions() as session:
        await membres.consentir(session, m.id, ConsentKind.WHATSAPP_CONTACT,
                                accorde=True, version="v1", source="test")
        await session.commit()
    await _deposer(ctx, m.id, "Une proposition")
    assert await envoi.vider_boite(ctx, m.id) == 0
    assert _corps() == []                                     # sans modèle, on attend en silence

    monkeypatch.setattr(ctx.settings, "whatsapp_template_news", "bering_nouvelles")
    assert await envoi.vider_boite(ctx, m.id) == 0
    assert await envoi.vider_boite(ctx, m.id) == 0
    assert _corps() == ["bering_nouvelles"]                   # une invitation, pas deux
    attente = [x for x in await _sortants(ctx) if x.kind == "text"]
    assert [(x.status, x.error_title) for x in attente] == [(MessageStatus.PENDING, envoi.BOITE)]

    # Le membre répond : la boîte part.
    from bering.whatsapp import simulateur
    async with ctx.sessions() as session:
        x = await session.get(Member, m.id)
        x.last_inbound_at = maintenant()
        await session.commit()
    simulateur._ENTRANTS[NUMERO] = time.time()
    assert await envoi.vider_boite(ctx, m.id) == 1
    assert _corps()[-1] == "Une proposition"


async def test_boite_reponse_perdue_ne_repart_pas(ctx, app, monkeypatch):
    m = await membre(ctx)
    await _deposer(ctx, m.id, "Premier", "Second")
    vrai = ctx.whatsapp.envoyer_texte

    async def perdue(*_args, **_kwargs):
        raise ErreurWhatsApp("réponse perdue", peut_etre_parti=True)

    monkeypatch.setattr(ctx.whatsapp, "envoyer_texte", perdue)
    with pytest.raises(ErreurWhatsApp):
        await envoi.vider_boite(ctx, m.id)
    premier, second = await _sortants(ctx)
    assert premier.status == MessageStatus.PENDING and "perdue" in premier.error_title
    assert second.error_title == envoi.BOITE

    monkeypatch.setattr(ctx.whatsapp, "envoyer_texte", vrai)
    assert await envoi.vider_boite(ctx, m.id) == 1
    assert _corps() == ["Second"]                             # le premier n'est pas doublé


async def test_boite_un_refus_definitif_n_arrete_pas_la_suite(ctx, app, monkeypatch):
    m = await membre(ctx)
    await _deposer(ctx, m.id, "Refusé", "Accepté")
    vrai = ctx.whatsapp.envoyer_texte

    async def selon(numero, texte, **options):
        if texte == "Refusé":
            raise ErreurWhatsApp("numéro inconnu", code=131026)
        return await vrai(numero, texte, **options)

    monkeypatch.setattr(ctx.whatsapp, "envoyer_texte", selon)
    assert await envoi.vider_boite(ctx, m.id) == 1
    refuse, parti = await _sortants(ctx)
    assert (refuse.status, refuse.error_code) == (MessageStatus.UNDELIVERED, 131026)
    assert parti.wa_message_id and parti.status != MessageStatus.UNDELIVERED


async def test_expedier_confie_une_panne_passagere_a_la_file(ctx, app, monkeypatch):
    m = await membre(ctx)
    vrai = ctx.whatsapp.envoyer_texte

    async def en_panne(*_args, **_kwargs):
        raise ErreurWhatsApp("Meta indisponible", code=131000, passagere=True)

    monkeypatch.setattr(ctx.whatsapp, "envoyer_texte", en_panne)
    assert await envoi.notifier(ctx, m.id, "Bonne nouvelle") == 0
    [ligne] = await _sortants(ctx)
    assert (ligne.status, ligne.error_title) == (MessageStatus.PENDING, envoi.BOITE)
    assert ("boite", {"member_id": str(m.id)}) in await taches_en_attente(ctx)

    monkeypatch.setattr(ctx.whatsapp, "envoyer_texte", vrai)
    await echu(ctx, "boite")
    assert _corps() == ["Bonne nouvelle"]
    assert (await _sortants(ctx))[0].wa_message_id


async def test_deux_envois_concurrents_ne_doublent_rien(ctx, app):
    m = await membre(ctx)
    await _deposer(ctx, m.id, "A", "B", "C", "D")
    envoyes = await asyncio.gather(*(envoi.vider_boite(ctx, m.id) for _ in range(3)))
    assert sum(envoyes) == 4
    assert sorted(_corps()) == ["A", "B", "C", "D"]
