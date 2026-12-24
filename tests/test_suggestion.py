"""
La suggestion de la semaine (§ 4.8) : une personne si elle tombe juste, sinon
une recherche à lancer, sinon rien ; quand elle se tait ; et ce que devient la
réponse du membre.
"""
from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from bering.core.temps import maintenant
from bering.db.models import (
    Direction,
    MatchRequest,
    MatchStatus,
    Member,
    MemberProfile,
    MemberType,
    Message,
    MessageStatus,
    RequestStatus,
)
from bering.services import orchestrateur, profil, suggestion, taches
from bering.textes import t
from tests.conftest import (
    adherent,
    demande_ouverte,
    echu,
    ecrire,
    sortants,
    taches_en_attente,
)
from tests.faux import analyse, brancher
from tests.test_matching import SOPHIE, _cercle, _matchs, classer

NOUVELLES = "On va recruter notre premier commercial chez Verdure en janvier"
IDEE = {"candidat": "C1",
        "recherche": "Cherche un dirigeant qui a recruté sa première équipe commerciale",
        "message": "Vous allez recruter votre premier commercial : je peux chercher un dirigeant "
                   "déjà passé par là. Je lance la recherche ?"}


async def _membre(ctx, *, texte: str | None = NOUVELLES, **champs) -> Member:
    """Accueil fini, profil suffisant, et des nouvelles données il y a une heure."""
    m = await adherent(ctx, **champs)
    async with ctx.sessions() as session:
        membre = await session.get(Member, m.id)
        membre.last_inbound_at = maintenant() - timedelta(hours=1)
        p = await profil.obtenir(session, m.id)
        p.role, p.sector, p.region = "fondatrice d'une startup SaaS", "tech", "bruxelles"
        p.company, p.needs = "Verdure", ["un CFO à temps partiel pour une levée de fonds seed"]
        p.summary_sent_at = maintenant() - timedelta(days=30)
        if texte:
            session.add(Message(id=uuid.uuid4(), member_id=m.id, direction=Direction.IN,
                                kind="text", body=texte, status=MessageStatus.DONE,
                                created_at=maintenant() - timedelta(hours=1)))
        await session.commit()
    assert await profil.plonger(ctx, m.id)
    return m


async def _suggerer(ctx, m: Member) -> None:
    await suggestion.suggerer(ctx, {"member_id": str(m.id)})


async def _demandes(ctx) -> list[MatchRequest]:
    async with ctx.sessions() as session:
        return list((await session.execute(
            select(MatchRequest).order_by(MatchRequest.created_at))).scalars())


async def _suggeree(ctx) -> Member:
    """Le cercle, un membre, et une recherche qui vient de lui être suggérée."""
    await _cercle(ctx)
    m = await _membre(ctx)
    await _suggerer(ctx, m)
    return m


async def test_une_personne_qui_tombe_juste_passe_d_abord(ctx, client):
    s = brancher(ctx)
    s.regle("classement", classer("levées de fonds seed"))
    cercle = await _cercle(ctx)
    m = await _membre(ctx)
    await _suggerer(ctx, m)
    [match] = await _matchs(ctx)
    assert (match.member_b_id, match.status, match.request_id) == (
        cercle[SOPHIE].id, MatchStatus.PROPOSED_A, None)
    [message] = await sortants(client)
    assert message["body"].startswith("Je pensais à vous 👇")
    assert "premier commercial" in s.appels("classement")[0].messages[0].content
    assert not s.appels("suggestion") and await _demandes(ctx) == []


async def test_sinon_une_recherche_a_lancer(ctx, client):
    s = brancher(ctx)
    s.regle("suggestion", IDEE)
    await _suggeree(ctx)
    [d] = await _demandes(ctx)
    assert (d.status, d.body, d.source) == (RequestStatus.SUGGESTED, IDEE["recherche"], "suggestion")
    [message] = await sortants(client)
    assert message["body"] == IDEE["message"]
    assert [b["id"] for b in message["buttons"]] == [f"s:oui:{d.id}", f"s:non:{d.id}"]
    # Le modèle ne lit ni l'entreprise du membre, ni l'identité de personne.
    [appel] = s.appels("suggestion")
    lu = appel.messages[0].content
    assert "premier commercial" in lu
    for terme in ("Verdure", "Sophie", "Lambert"):
        assert terme not in lu


async def test_un_candidat_seulement_proche_ne_suffit_pas(ctx, client):
    s = brancher(ctx)
    s.regle("classement", classer("levées de fonds seed", verdict="proche", manque="La région."))
    s.regle("suggestion", IDEE)
    await _suggeree(ctx)
    assert await _matchs(ctx) == []
    assert [d.status for d in await _demandes(ctx)] == [RequestStatus.SUGGESTED]


@pytest.mark.parametrize("sortie", [
    {"candidat": "", "recherche": "", "message": ""},                       # rien de pertinent
    IDEE | {"candidat": "C99"},                                             # personne derrière
    IDEE | {"message": "Sophie Lambert pourrait vous aider. Je lance ?"},   # trahit B
    IDEE | {"recherche": "Cherche un commercial pour Verdure"},             # trahit A
], ids=["vide", "inconnu", "trahit-b", "trahit-a"])
async def test_rien_plutot_que_n_importe_quoi(ctx, client, sortie):
    s = brancher(ctx)
    s.regle("suggestion", sortie)
    m = await _suggeree(ctx)
    assert await sortants(client) == [] and await _demandes(ctx) == []
    async with ctx.sessions() as session:       # et l'on n'y revient pas dans la semaine
        assert (await session.get(MemberProfile, m.id)).suggested_at is not None


async def test_deux_questions_le_texte_fixe(ctx, client):
    s = brancher(ctx)
    s.regle("suggestion", IDEE | {"message": "Vous recrutez ? Je lance la recherche ?"})
    await _suggeree(ctx)
    [message] = await sortants(client)
    assert message["body"] == t("suggestion", "fr", recherche=IDEE["recherche"])


async def test_une_par_semaine(ctx, client):
    s = brancher(ctx)
    s.regle("suggestion", IDEE)
    m = await _suggeree(ctx)
    await _suggerer(ctx, m)
    assert len(await sortants(client)) == 1 and len(s.appels("suggestion")) == 1


@pytest.mark.parametrize("cas", ["expert", "accueil", "demande", "sans_nouvelles", "coupee"])
async def test_quand_elle_se_tait(ctx, client, cas):
    s = brancher(ctx)
    s.regle("suggestion", IDEE)
    await _cercle(ctx)
    m = await _membre(ctx, texte=None if cas == "sans_nouvelles" else NOUVELLES,
                      **({"member_type": MemberType.EXPERT} if cas == "expert" else {}))
    if cas == "demande":
        await demande_ouverte(ctx, m.id, "Cherche un avocat")
    if cas == "coupee":
        ctx.settings = ctx.settings.model_copy(update={"suggestion_enabled": False})
    if cas == "accueil":
        async with ctx.sessions() as session:
            (await session.get(MemberProfile, m.id)).summary_sent_at = None
            await session.commit()
    await _suggerer(ctx, m)
    assert await sortants(client) == [] and not s.appels("suggestion")


async def test_il_ecrit_encore_on_attend(ctx):
    s = brancher(ctx)
    m = await _membre(ctx)
    async with ctx.sessions() as session:
        (await session.get(Member, m.id)).last_inbound_at = maintenant() - timedelta(minutes=2)
        await session.commit()
    await _suggerer(ctx, m)
    assert (taches.SUGGERER, {"member_id": str(m.id)}) in await taches_en_attente(ctx)
    assert not s.appels("suggestion")


async def test_modele_en_panne_la_tache_est_rejouee(ctx):
    s = brancher(ctx)
    s.pannes.add("suggestion")
    await _cercle(ctx)
    m = await _membre(ctx)
    with pytest.raises(suggestion.SuggestionIndisponible):
        await _suggerer(ctx, m)
    async with ctx.sessions() as session:
        assert (await session.get(MemberProfile, m.id)).suggested_at is None


# ── Sa réponse ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("par_bouton", [True, False])
async def test_oui_ouvre_la_recherche(ctx, client, par_bouton):
    s = brancher(ctx)
    s.regle("suggestion", IDEE)
    await _suggeree(ctx)
    [d] = await _demandes(ctx)
    await ecrire(client, "Oui", bouton=f"s:oui:{d.id}" if par_bouton else None)
    await ctx.travailleur.vider()
    [d] = await _demandes(ctx)
    assert d.status == RequestStatus.OPEN and d.expires_at
    corps = [m["body"] for m in await sortants(client)]
    assert corps[1] == t("recherche_lancee", "fr")
    assert not s.appels("analyse_tour")

    # Le bouton, touché une seconde fois, n'ouvre rien de plus.
    await ecrire(client, "Oui", bouton=f"s:oui:{d.id}")
    await ctx.travailleur.vider()
    assert len(await _demandes(ctx)) == 1
    assert (await sortants(client))[-1]["body"] == t("suggestion_traitee", "fr")


async def test_non_clot_la_suggestion(ctx, client):
    s = brancher(ctx)
    s.regle("suggestion", IDEE)
    await _suggeree(ctx)
    [d] = await _demandes(ctx)
    await ecrire(client, "Pas maintenant", bouton=f"s:non:{d.id}")
    await ctx.travailleur.vider()
    assert [x.status for x in await _demandes(ctx)] == [RequestStatus.CANCELLED]
    assert (await sortants(client))[-1]["body"] == t("suggestion_refusee", "fr")


async def test_le_bouton_d_un_autre_ne_fait_rien(ctx, client):
    s = brancher(ctx)
    s.regle("suggestion", IDEE)
    await _suggeree(ctx)
    [d] = await _demandes(ctx)
    await adherent(ctx, "32470000777")
    await ecrire(client, "Oui", tel="32470000777", bouton=f"s:oui:{d.id}")
    await ctx.travailleur.vider()
    assert [x.status for x in await _demandes(ctx)] == [RequestStatus.SUGGESTED]


async def test_il_la_reformule_une_seule_demande_reste(ctx, client):
    s = brancher(ctx)
    s.regle("suggestion", IDEE)
    await _suggeree(ctx)
    s.regle("analyse_tour", analyse("demande", demande={
        "texte": "Cherche un directeur commercial", "assez_precise": True}))
    await ecrire(client, "Oui mais plutôt un directeur commercial")
    await ctx.travailleur.vider()
    assert IDEE["recherche"] in s.appels("analyse_tour")[0].system
    assert {(x.body, x.status) for x in await _demandes(ctx)} == {
        (IDEE["recherche"], RequestStatus.CANCELLED),
        ("Cherche un directeur commercial", RequestStatus.OPEN)}


# ── Ce qui la déclenche ───────────────────────────────────────────────────────

async def test_apres_le_point_de_la_semaine(ctx, client):
    s = brancher(ctx)
    s.regle("suggestion", IDEE)
    await _cercle(ctx)
    m = await _membre(ctx, texte=None)
    s.regle("analyse_tour", analyse("info_profil"))
    await ecrire(client, "Bonjour, tout va bien")            # sans point demandé : rien
    await ctx.travailleur.vider()
    attendue = (taches.SUGGERER, {"member_id": str(m.id)})
    assert attendue not in await taches_en_attente(ctx)

    async with ctx.sessions() as session:
        (await session.get(MemberProfile, m.id)).checkin_at = maintenant()
        await session.commit()
    await ecrire(client, NOUVELLES)
    await ctx.travailleur.vider()
    assert attendue in await taches_en_attente(ctx)
    async with ctx.sessions() as session:
        (await session.get(Member, m.id)).last_inbound_at = maintenant() - timedelta(minutes=20)
        await session.commit()
    await echu(ctx, taches.SUGGERER)
    assert (await sortants(client))[-1]["body"] == IDEE["message"]


async def test_apres_un_appel(ctx):
    from bering.services import appels
    from tests.test_appels import FauxNavigateur, Lignes, _appel, _jouer
    s = brancher(ctx)
    s.regle("compte_rendu_appel", {"resume": "- Recrute un commercial.", "faits": {},
                                   "rencontres": [], "demandes": []})
    m = await _membre(ctx, texte=None)
    appel_id, _ = await _appel(ctx, m.id)
    await _jouer(ctx, appel_id, FauxNavigateur(), Lignes())
    await echu(ctx, appels.TACHE_CLORE)
    assert (taches.SUGGERER, {"member_id": str(m.id)}) in await taches_en_attente(ctx)
    async with ctx.sessions() as session:
        assert "Recrute un commercial" in await suggestion._nouvelles(session, m.id)


async def test_reglages_coherents(ctx):
    assert suggestion.MAX_DEMANDES == orchestrateur.MAX_DEMANDES
    # Une semaine entre deux points : la suggestion doit pouvoir suivre chacun.
    assert ctx.settings.suggestion_interval_days < 7
