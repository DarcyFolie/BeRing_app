"""
Les propositions proactives (§ 4.7) : qui la ronde revoit, le plafond de
`cap_days` jours toutes sources confondues, le seuil plus haut, le même double
opt-in qu'une demande ; et le plafond des experts sur trente jours (§ 9).
"""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import select, update

from bering.core.temps import maintenant
from bering.db.models import (
    ConsentKind,
    Job,
    JobStatus,
    Match,
    MatchStatus,
    Member,
    MemberProfile,
    MemberType,
)
from bering.services import matching, membres, proactif, profil, reglages
from tests.conftest import ADMIN, adherent, demande_ouverte, ecrire, equipe, sortants
from tests.faux import brancher
from tests.test_matching import SOPHIE, _candidats, _cercle, _matchs, classer

BESOIN = "un CFO à temps partiel pour préparer une levée de fonds seed"
LEROY = "32499000105"   # l'expert du cercle de démonstration


async def _chercheur(ctx, numero: str = "32470123456", **champs) -> Member:
    """Un demandeur au profil suffisant, avec un besoin et ses vecteurs."""
    a = await adherent(ctx, numero, **champs)
    async with ctx.sessions() as session:
        pa = await profil.obtenir(session, a.id)
        pa.role, pa.sector, pa.region = "fondatrice d'une startup SaaS", "tech", "bruxelles"
        pa.needs = [BESOIN]
        await session.commit()
    assert await profil.plonger(ctx, a.id)
    return a


async def _match(ctx, a_id: uuid.UUID, b_id: uuid.UUID, *, statut=MatchStatus.EXPIRED,
                 il_y_a: timedelta = timedelta(days=1), **dates) -> None:
    """Une proposition passée, de A vers B, faite il y a `il_y_a`."""
    quand = maintenant() - il_y_a
    async with ctx.sessions() as session:
        session.add(Match(id=uuid.uuid4(), code=await matching.nouveau_code(session),
                          member_a_id=a_id, member_b_id=b_id, status=statut, score=80,
                          reason_a="-", reason_b="-", preview_a="-", preview_b="-",
                          proposed_a_at=quand, proposed_b_at=quand, **dates))
        await session.commit()


async def test_une_proposition_proactive_evidente(ctx, client):
    s = brancher(ctx)
    s.regle("classement", classer("levées de fonds seed"))
    await equipe(ctx)
    cercle = await _cercle(ctx)
    a = await _chercheur(ctx)
    async with ctx.sessions() as session:
        await reglages.ecrire(session, reglages.VALIDATION_ADMIN, True)
        await session.commit()
    await proactif.chercher(ctx, {"member_id": str(a.id)})

    [m] = await _matchs(ctx)
    assert (m.request_id, m.status, m.member_b_id) == (None, MatchStatus.PROPOSED_A,
                                                       cercle[SOPHIE].id)
    [proposition] = await sortants(client)
    assert proposition["body"].startswith("Je pensais à vous 👇")
    assert [b["id"] for b in proposition["buttons"]] == [f"a:oui:{m.code}", f"a:non:{m.code}"]
    [classement] = s.appels("classement")
    assert "A n'a RIEN demandé" in classement.messages[0].content
    assert BESOIN in classement.messages[0].content
    async with ctx.sessions() as session:
        assert (await session.get(MemberProfile, a.id)).proactive_checked_at is not None
        # Sollicité à son tour : ni proposé en B, ni revu, pendant `cap_days` jours.
        assert a.id in set((await session.execute(
            matching.sollicites(ctx.settings.cap_days))).scalars())

    # Le même double opt-in qu'une demande ; l'équipe voit qu'il n'a rien demandé.
    await ecrire(client, "Oui", bouton=f"a:oui:{m.code}")
    await ctx.travailleur.vider()
    [validation] = await sortants(client, ADMIN)
    assert f"Sans demande (proposition proactive) — besoins : {BESOIN}" in validation["body"]


async def test_sous_le_seuil_proactif_on_se_tait(ctx, client):
    s = brancher(ctx)
    # Assez pour une demande (`match_threshold`), pas pour une proposition non sollicitée.
    s.regle("classement", classer("levées de fonds seed", score=75))
    await _cercle(ctx)
    a = await _chercheur(ctx)
    await proactif.chercher(ctx, {"member_id": str(a.id)})
    assert await _matchs(ctx) == [] and await sortants(client) == []

    await proactif.chercher(ctx, {"member_id": str(a.id)})   # revu : pas avant sept jours
    assert len(s.appels("classement")) == 1


async def test_qui_la_ronde_revoit(ctx):
    brancher(ctx)
    tiers = await adherent(ctx, "32470000009")            # sans profil : jamais revu
    libre = await _chercheur(ctx, "32470000001")
    demande = await _chercheur(ctx, "32470000002")
    await demande_ouverte(ctx, demande.id, BESOIN)          # déjà cherché
    sollicite = await _chercheur(ctx, "32470000003")
    await _match(ctx, tiers.id, sollicite.id)               # proposé en B hier
    expert = await _chercheur(ctx, "32470000004", member_type=MemberType.EXPERT)
    revu = await _chercheur(ctx, "32470000005")
    revu_jadis = await _chercheur(ctx, "32470000006")
    presente = await _chercheur(ctx, "32470000007")
    await _match(ctx, tiers.id, presente.id, statut=MatchStatus.INTRODUCED,
                 il_y_a=timedelta(days=10), introduced_at=maintenant() - timedelta(days=2))
    plafond_passe = await _chercheur(ctx, "32470000008")
    await _match(ctx, tiers.id, plafond_passe.id, statut=MatchStatus.DECLINED_B,
                 il_y_a=timedelta(days=ctx.settings.cap_days + 2))
    sans_partage = await _chercheur(ctx, "32470000010")
    async with ctx.sessions() as session:
        await membres.consentir(session, sans_partage.id, ConsentKind.ANONYMIZED_SHARING,
                                accorde=False, version="test", source="test")
        await session.execute(update(MemberProfile).where(MemberProfile.member_id == revu.id)
                              .values(proactive_checked_at=maintenant() - timedelta(days=2)))
        await session.execute(update(MemberProfile).where(MemberProfile.member_id == revu_jadis.id)
                              .values(proactive_checked_at=maintenant() - timedelta(days=8)))
        await session.commit()

    await proactif.ronde(ctx, {})
    async with ctx.sessions() as session:
        taches = (await session.execute(select(Job).where(Job.status == JobStatus.QUEUED))
                  ).scalars().all()
    revus = {j.payload["member_id"] for j in taches if j.kind == proactif.TACHE}
    assert revus == {str(libre.id), str(revu_jadis.id), str(plafond_passe.id)}
    assert all(j.concurrency_key == "matching" for j in taches if j.kind == proactif.TACHE)
    [suivante] = [j for j in taches if j.kind == proactif.RONDE]
    assert suivante.run_at > maintenant() + timedelta(hours=23)
    assert not {str(x.id) for x in (expert, sollicite, presente, sans_partage, demande, revu)} & revus


async def test_la_ronde_se_tait_quand_elle_est_coupee(ctx):
    brancher(ctx)
    await _chercheur(ctx)
    ctx.settings = ctx.settings.model_copy(update={"proactive_enabled": False})
    await proactif.ronde(ctx, {})
    async with ctx.sessions() as session:
        assert (await session.execute(select(Job))).first() is None


async def test_un_expert_sollicite_au_plus_n_fois_en_trente_jours(ctx):
    brancher(ctx)
    cercle = await _cercle(ctx)
    leroy = cercle[LEROY]
    a = await adherent(ctx)
    autres = [await adherent(ctx, f"3247000002{i}") for i in range(ctx.settings.expert_cap_30_days)]
    besoin = "mentorat de dirigeants"
    for i, x in enumerate(autres[:-1]):                      # hors du plafond de trois jours
        await _match(ctx, x.id, leroy.id, il_y_a=timedelta(days=5 + i))
    assert LEROY in await _candidats(ctx, a, besoin)
    await _match(ctx, autres[-1].id, leroy.id, il_y_a=timedelta(days=20))
    assert LEROY not in await _candidats(ctx, a, besoin)

    # Au-delà de trente jours, une sollicitation ne compte plus.
    async with ctx.sessions() as session:
        await session.execute(update(Match).where(Match.member_b_id == leroy.id)
                              .values(proposed_b_at=maintenant() - timedelta(days=31)))
        await session.commit()
    assert LEROY in await _candidats(ctx, a, besoin)

    # Le plafond ne vise que les experts.
    async with ctx.sessions() as session:
        await session.execute(update(Match).where(Match.member_b_id == leroy.id)
                              .values(proposed_b_at=maintenant() - timedelta(days=10)))
        await session.execute(update(Member).where(Member.id == leroy.id)
                              .values(member_type=MemberType.HYBRID))
        await session.commit()
    assert LEROY in await _candidats(ctx, a, besoin)
