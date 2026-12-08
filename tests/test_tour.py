"""
Le tour de la phase 0, de bout en bout : un membre écrit sur « WhatsApp » (le
simulateur), BeRing répond, la livraison est suivie. C'est le résultat attendu
de la phase 0 : « un message envoyé et reçu ».
"""
from __future__ import annotations

import time
import uuid
from datetime import timedelta

from sqlalchemy import select, update

from bering.core.temps import maintenant
from bering.db.models import Direction, Job, JobStatus, LlmCall, Member, Message, MessageStatus
from bering.llm.service import LLMService
from bering.services import tour
from bering.whatsapp import simulateur
from bering.whatsapp.client import ErreurWhatsApp
from tests.conftest import NUMERO, membre, nouveau_wamid, poster_signe, statuts_livres
from tests.test_llm import Faux


async def _ecrire(client, texte: str, nom: str | None = "Camille") -> None:
    reponse = await client.post("/dev/wa/inbound",
                                json={"phone": "+32 470 12 34 56", "name": nom, "text": texte})
    assert reponse.status_code == 200, reponse.text


async def _fil(client) -> list[dict]:
    return (await client.get("/dev/wa/thread", params={"phone": "+32470123456"})).json()


async def test_un_message_envoye_et_recu(ctx, client):
    await _ecrire(client, "Bonjour, je cherche quelqu'un qui connaît les subsides wallons")
    assert await ctx.travailleur.vider() == 1
    await statuts_livres()
    entrant, sortant = await _fil(client)
    assert (entrant["direction"], entrant["status"]) == ("in", "traite")
    assert (sortant["direction"], sortant["status"]) == ("out", "lu")
    assert sortant["body"].startswith("Bonjour Camille ! Ici BeRing.")
    # Les coches bleues et « en train d'écrire… » sont parties avant la réponse.
    [envoi] = simulateur.ENVOYES
    assert envoi["to"] == NUMERO and envoi["corps"]["text"]["body"] == sortant["body"]


async def test_reponse_redigee_par_le_modele(ctx, client):
    faux = Faux(texte="Merci Camille, bien reçu : l'équipe revient vers vous ici.")
    ctx.llm = LLMService(ctx.settings, ctx.sessions, {"claude": faux})
    await _ecrire(client, "Bonjour")
    await _ecrire(client, "je cherche un CFO")
    assert await ctx.travailleur.vider() == 1          # une rafale, un tour
    await statuts_livres()
    *entrants, sortant = await _fil(client)
    assert [e["status"] for e in entrants] == ["traite", "traite"]
    assert sortant["body"] == faux.texte

    [(_modele, demande)] = faux.demandes
    assert demande.system.rstrip().endswith("Réponds en français, en vouvoyant.")
    assert "Camille" in demande.system
    assert [(m.role, m.content) for m in demande.messages] == [
        ("user", "Bonjour\nje cherche un CFO")]
    async with ctx.sessions() as session:
        appel = (await session.execute(select(LlmCall))).scalar_one()
    assert (appel.purpose, appel.ok, appel.member_id is not None) == ("accueil_phase0", True, True)


async def test_modele_en_panne_texte_fixe(ctx, client):
    ctx.llm = LLMService(ctx.settings, ctx.sessions, {"claude": Faux(panne="surcharge")})
    await _ecrire(client, "Bonjour")
    await ctx.travailleur.vider()
    *_, sortant = await _fil(client)
    assert sortant["body"].startswith("Bonjour Camille ! Ici BeRing.")


async def test_reponse_en_neerlandais(ctx, client):
    await _ecrire(client, "Hallo, ik zoek een boekhouder voor mijn bedrijf", nom=None)
    await ctx.travailleur.vider()
    *_, sortant = await _fil(client)
    assert sortant["body"].startswith("Hallo! Hier BeRing.")
    async with ctx.sessions() as session:
        assert (await session.execute(select(Member.preferred_language))).scalar_one() == "nl"


async def test_on_repond_dans_la_langue_du_message(ctx, client):
    """Écrit d'abord en français, puis en néerlandais : la réponse suit le message."""
    await _ecrire(client, "Bonjour, je cherche un CFO")
    await ctx.travailleur.vider()
    await _ecrire(client, "Hallo, ik zoek een boekhouder voor mijn bedrijf")
    await ctx.travailleur.vider()
    await _ecrire(client, "ok")              # rien à deviner : la langue rangée (fr)
    await ctx.travailleur.vider()
    reponses = [m["body"] for m in await _fil(client) if m["direction"] == "out"]
    assert [r.split()[0] for r in reponses] == ["Bonjour", "Hallo", "Bonjour"]


async def test_message_vocal(ctx, client):
    simulateur._ENTRANTS[NUMERO] = time.time()
    charge = simulateur.notification_message("t-numero", NUMERO, None, nouveau_wamid(), "")
    brut = charge["entry"][0]["changes"][0]["value"]["messages"][0]
    del brut["text"]
    brut.update(type="audio", audio={"id": "media-1", "mime_type": "audio/ogg"})
    await poster_signe(client, charge)
    await ctx.travailleur.vider()
    *_, sortant = await _fil(client)
    assert sortant["body"] == tour.TEXTES["non_lisible"]["fr"]


async def test_message_trop_ancien_sans_reponse_d_office(ctx, client):
    simulateur._ENTRANTS[NUMERO] = time.time()
    il_y_a_sept_heures = int(time.time()) - 7 * 3600
    await poster_signe(client, simulateur.notification_message(
        "t-numero", NUMERO, None, nouveau_wamid(), "Bonjour", horodatage=il_y_a_sept_heures))
    await ctx.travailleur.vider()
    [entrant] = await _fil(client)
    assert entrant["status"] == "ignore"


async def test_panne_passagere_de_meta_le_tour_est_rejoue(ctx, client, monkeypatch):
    vrai = ctx.whatsapp.envoyer_texte

    async def en_panne(*_args, **_kwargs):
        raise ErreurWhatsApp("HTTP 503", statut=503, passagere=True)

    monkeypatch.setattr(ctx.whatsapp, "envoyer_texte", en_panne)
    await _ecrire(client, "Bonjour")
    await ctx.travailleur.vider()
    async with ctx.sessions() as session:
        job = (await session.execute(select(Job))).scalar_one()
        entrant = (await session.execute(
            select(Message).where(Message.direction == Direction.IN))).scalar_one()
    assert (job.status, job.attempts) == (JobStatus.QUEUED, 1)
    assert entrant.status == MessageStatus.RECEIVED      # rendu à la file

    monkeypatch.setattr(ctx.whatsapp, "envoyer_texte", vrai)
    async with ctx.sessions() as session:
        await session.execute(update(Job).values(run_at=maintenant()))
        await session.commit()
    await ctx.travailleur.vider()
    await statuts_livres()
    fil = await _fil(client)
    assert [(m["direction"], m["status"]) for m in fil] == [
        ("in", "traite"), ("out", "non_delivre"), ("out", "lu")]


async def test_refus_definitif_de_meta(ctx, client):
    await _ecrire(client, "Bonjour")
    simulateur._ENTRANTS.clear()            # Meta ne voit plus la fenêtre ouverte
    await ctx.travailleur.vider()
    entrant, sortant = await _fil(client)
    assert (entrant["status"], sortant["status"]) == ("echec", "non_delivre")
    async with ctx.sessions() as session:
        assert (await session.execute(select(Job.status))).scalar_one() == JobStatus.DONE


async def _orphelin(ctx) -> Member:
    """Un message resté « en cours » : le tour qui le traitait est tombé en route."""
    m = await membre(ctx)
    async with ctx.sessions() as session:
        session.add(Message(id=uuid.uuid4(), member_id=m.id, direction=Direction.IN,
                            kind="text", body="Bonjour", status=MessageStatus.PROCESSING,
                            wa_message_id=nouveau_wamid(),
                            wa_timestamp=maintenant() - timedelta(minutes=1)))
        await session.commit()
    return m


async def test_tour_tombe_en_route_repris(ctx, client):
    m = await _orphelin(ctx)
    await tour.jouer(ctx, {"member_id": str(m.id)})
    entrant, sortant = await _fil(client)
    assert (entrant["status"], sortant["direction"]) == ("traite", "out")


async def test_orphelin_deja_repondu_pas_de_doublon(ctx, client):
    m = await _orphelin(ctx)
    async with ctx.sessions() as session:
        session.add(Message(id=uuid.uuid4(), member_id=m.id, direction=Direction.OUT,
                            kind="text", body="Bonjour !", status=MessageStatus.SENT,
                            wa_message_id=nouveau_wamid()))
        await session.commit()
    await tour.jouer(ctx, {"member_id": str(m.id)})
    assert [(x["direction"], x["status"]) for x in await _fil(client)] == [
        ("in", "traite"), ("out", "envoye")]
    assert not simulateur.ENVOYES
