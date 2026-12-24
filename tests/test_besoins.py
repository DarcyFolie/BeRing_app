"""Les besoins non couverts : notés, levés, qualifiés, et lus par l'équipe sans aucun nom."""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import select, text

from bering.core.temps import maintenant
from bering.db.models import Match, MatchRequest, MatchStatus, RequestStatus
from bering.prompts.besoin import PROFILS
from bering.services import besoins, effacement, mises_en_relation, profil
from tests.conftest import adherent, demande_ouverte, echu, equipe, taches_en_attente
from tests.faux import brancher
from tests.test_admin import _commande
from tests.test_matching import CFO, _cercle, _chercher, classer

LEVEE = "levées de fonds seed"


async def _lire(ctx, d) -> MatchRequest:
    async with ctx.sessions() as session:
        return await session.get(MatchRequest, d.id)


async def _manque(ctx, membre, genre: str | None, libelle: str | None = None, *, jours: int = 0,
                  statut: RequestStatus = RequestStatus.OPEN) -> None:
    async with ctx.sessions() as session:
        session.add(MatchRequest(id=uuid.uuid4(), member_id=membre.id, status=statut, body="x",
                                 uncovered_at=maintenant() - timedelta(days=jours),
                                 missing_profile=genre, missing_label=libelle))
        await session.commit()


async def test_personne_le_besoin_est_note_puis_qualifie(ctx, client):
    s = brancher(ctx)
    s.regle("besoin", {"profil": "finance", "libelle": "CFO à temps partiel, levée seed"})
    a = await adherent(ctx)
    d = await demande_ouverte(ctx, a.id, CFO)
    await _chercher(ctx, d)
    note = await _lire(ctx, d)
    assert note.uncovered_at and note.missing_profile is None
    assert (besoins.TACHE, {"request_id": str(d.id)}) in await taches_en_attente(ctx)
    await echu(ctx, besoins.TACHE)
    note = await _lire(ctx, d)
    assert (note.missing_profile, note.missing_label) == ("finance", "CFO à temps partiel, levée seed")
    async with ctx.sessions() as session:       # le libellé vient du membre : chiffré au repos
        brut = (await session.execute(text("SELECT missing_label FROM requests"))).scalar_one()
    assert "CFO" not in brut


async def test_un_proche_ou_un_angle_laisse_le_besoin_un_exact_non(ctx, client):
    s = brancher(ctx)
    await _cercle(ctx)
    for i, (verdict, manque) in enumerate((("proche", True), ("angle", True), ("exact", False))):
        s.regle("classement", classer(LEVEE, verdict=verdict, manque="x"))
        a = await adherent(ctx, f"3247000010{i}")
        d = await demande_ouverte(ctx, a.id, CFO)
        await _chercher(ctx, d)
        assert bool((await _lire(ctx, d)).uncovered_at) is manque, verdict
        async with ctx.sessions() as session:       # Sophie redevient disponible
            await session.execute(Match.__table__.delete())
            await session.commit()


async def test_un_exact_arrive_plus_tard_leve_le_besoin(ctx, client):
    s = brancher(ctx)
    await _cercle(ctx)
    a = await adherent(ctx)
    d = await demande_ouverte(ctx, a.id, CFO)
    await _chercher(ctx, d)
    assert (await _lire(ctx, d)).uncovered_at
    s.regle("classement", classer(LEVEE))
    await _chercher(ctx, d, premiere=False)
    assert (await _lire(ctx, d)).uncovered_at is None


async def test_un_exact_refuse_et_personne_d_autre(ctx, client):
    s = brancher(ctx)
    s.regle("classement", classer(LEVEE))
    await _cercle(ctx)
    a = await adherent(ctx)
    d = await demande_ouverte(ctx, a.id, CFO)
    await _chercher(ctx, d)
    async with ctx.sessions() as session:
        match = (await session.execute(select(Match))).scalar_one()
        assert match.status == MatchStatus.PROPOSED_A
        await mises_en_relation.repondre_a(ctx, session, match, False)
        await session.commit()
    s.regle("classement", {"classement": [], "immediat": False})
    await echu(ctx, "chercher")
    assert (await _lire(ctx, d)).uncovered_at


async def test_modele_en_panne_la_tache_attend_et_le_besoin_compte(ctx, client):
    s = brancher(ctx)
    s.pannes.add("besoin")
    await equipe(ctx)
    a = await adherent(ctx)
    d = await demande_ouverte(ctx, a.id, CFO)
    await _chercher(ctx, d)
    await echu(ctx, besoins.TACHE)
    assert (besoins.TACHE, {"request_id": str(d.id)}) in await taches_en_attente(ctx)
    assert "1. Pas encore classé — 1 demande, 1 membre (région inconnue 1)" in \
        await _commande(ctx, client, "besoins")


async def test_un_type_inconnu_tombe_dans_autre(ctx, client):
    s = brancher(ctx)
    s.regle("besoin", {"profil": "licorne", "libelle": ""})
    a = await adherent(ctx)
    d = await demande_ouverte(ctx, a.id, CFO)
    await _chercher(ctx, d)
    await echu(ctx, besoins.TACHE)
    note = await _lire(ctx, d)
    assert (note.missing_profile, note.missing_label) == ("autre", None)


async def test_la_commande_besoins(ctx, client):
    await equipe(ctx)
    assert await _commande(ctx, client, "besoins") == "Aucun besoin non couvert sur 90 jours."
    a = await adherent(ctx, "32470000201", first_name="Camille")
    b = await adherent(ctx, "32470000202", first_name="Jeanne")
    async with ctx.sessions() as session:
        (await profil.obtenir(session, a.id)).region = "wallonie"
        (await profil.obtenir(session, b.id)).region = "bruxelles"
        await session.commit()
    # Trois demandes du même membre pèsent moins que deux membres différents.
    for _ in range(3):
        await _manque(ctx, a, "juridique", "avocat en droit du travail")
    await _manque(ctx, a, "investisseur", "investisseur seed santé")
    await _manque(ctx, b, "investisseur", "business angel", jours=40)
    await _manque(ctx, b, "tech", "a disparu", statut=RequestStatus.SATISFIED)
    await _manque(ctx, b, "tech", "a disparu", statut=RequestStatus.CANCELLED)
    await _manque(ctx, b, "rh", "recruteur tech", statut=RequestStatus.EXPIRED)
    await _manque(ctx, b, "rh", "trop vieux", jours=100)
    message = await _commande(ctx, client, "besoins")
    assert message == (
        "Profils à inviter en priorité (90 jours) : 6 demandes sans le bon profil, 2 membres.\n\n"
        "1. Investisseur — 2 demandes, 2 membres (Wallonie 1, Bruxelles 1)\n"
        "   • investisseur seed santé\n   • business angel\n\n"
        "2. Avocat, notaire, juriste — 3 demandes, 1 membre (Wallonie 3)\n"
        "   • avocat en droit du travail\n\n"
        "3. Expert RH, recrutement — 1 demande, 1 membre (Bruxelles 1)\n   • recruteur tech")
    assert "Camille" not in message and "Jeanne" not in message
    assert "business angel" not in await _commande(ctx, client, "besoins 30")
    for absurde in ("besoins 0", "besoins ²", "besoins 99999999999", "besoins hier"):
        assert "(90 jours)" in await _commande(ctx, client, absurde)


async def test_l_effacement_emporte_les_besoins(ctx, client):
    a = await adherent(ctx)
    await _manque(ctx, a, "juridique", "avocat")
    async with ctx.sessions() as session:
        await effacement.effacer(session, a)
        await session.commit()
        assert (await session.execute(select(MatchRequest))).first() is None


def test_le_vocabulaire_tient_dans_sa_colonne():
    assert all(len(cle) <= MatchRequest.missing_profile.type.length for cle in PROFILS)
