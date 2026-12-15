"""
Le matching sur le cercle de démonstration (`bering/demo.py`) : filtres stricts,
ordre sémantique, seuil, anonymat de tout ce qui part avant le double accord.
"""
from __future__ import annotations

import re
import uuid
from datetime import timedelta

from sqlalchemy import select, update

from bering import demo
from bering.core.temps import maintenant
from bering.db.models import (
    ConsentKind,
    Job,
    JobStatus,
    Match,
    MatchRequest,
    MatchStatus,
    Member,
    MemberStatus,
    RequestStatus,
)
from bering.services import matching, membres, profil
from bering.textes import t
from tests.conftest import (
    adherent,
    demande_ouverte,
    sortants,
    taches_en_attente,
)
from tests.faux import brancher, vecteur

SOPHIE, PIETER, MARC, HANNAH = "32499000101", "32499000102", "32499000103", "32499000114"
CFO = "Cherche un CFO à temps partiel pour préparer une levée de fonds seed"


def classer(*mots: str, verdict: str = "exact", lien: str = "expert", manque: str = "",
            piste: str = "", **textes: str):
    """Classe les candidats dont la fiche contient ces mots, dans l'ordre des mots."""
    defaut = {"raison_a": "Elle a mené plusieurs levées seed.",
              "raison_b": "Une levée seed comme celles que vous accompagnez.",
              "apercu_a": "Une fondatrice qui prépare sa levée seed.",
              "apercu_b": "Une CFO indépendante, spécialiste des levées."} | textes

    def regle(demande):
        blocs = re.findall(r"### (C\d+) \(langue du candidat : \w+\)\n\n(.*?)(?=\n### C|\Z)",
                           demande.messages[0].content, re.S)
        sortie: list[dict] = []
        for mot in mots:
            for etiquette, fiche in blocs:
                if mot.lower() in fiche.lower() and etiquette not in [x["candidat"] for x in sortie]:
                    sortie.append({"candidat": etiquette, "verdict": verdict, "lien": lien,
                                   "manque": manque, **defaut})
        return {"classement": sortie, "piste": piste}
    return regle


async def _cercle(ctx, *, vecteurs: bool = True) -> dict[str, Member]:
    # Les dix-sept premiers : les filtres et le plafond de candidats s'éprouvent sur eux.
    ids = await demo.semer(ctx, demo.CERCLE[:17])
    if vecteurs:
        await demo.vecteurs(ctx, ids)
    async with ctx.sessions() as session:
        return {m.phone: m for m in (await session.execute(
            select(Member).where(Member.id.in_(ids)))).scalars()}


async def _chercher(ctx, d: MatchRequest, premiere: bool = True) -> None:
    await matching.chercher(ctx, {"request_id": str(d.id), "premiere": premiere})


async def _matchs(ctx) -> list[Match]:
    async with ctx.sessions() as session:
        return list((await session.execute(select(Match).order_by(Match.created_at))).scalars())


async def _candidats(ctx, a: Member, texte: str = CFO) -> list[str]:
    async with ctx.sessions() as session:
        a = await session.get(Member, a.id)
        liste = await matching.candidats(ctx, session, a, vecteur(texte))
    return [c.membre.phone for c in liste]


async def test_proposition_anonyme_a_a(ctx, client):
    s = brancher(ctx)
    s.regle("classement", classer("levées de fonds seed"))
    cercle = await _cercle(ctx)
    a = await adherent(ctx)
    d = await demande_ouverte(ctx, a.id, CFO)
    await _chercher(ctx, d)

    [m] = await _matchs(ctx)
    assert (m.status, m.member_b_id, m.score) == (MatchStatus.PROPOSED_A, cercle[SOPHIE].id, 2)
    [proposition] = await sortants(client)
    assert proposition["body"].startswith("J'ai peut-être quelqu'un pour vous")
    assert "Une CFO indépendante, spécialiste des levées." in proposition["body"]
    assert "finance et assurance · Wallonie" in proposition["body"]
    assert f"(réf. {m.code})" in proposition["body"]
    assert [b["id"] for b in proposition["buttons"]] == [f"a:oui:{m.code}", f"a:non:{m.code}"]
    for terme in ("Sophie", "Lambert", "Lambert Finance", SOPHIE[-6:]):
        assert terme not in proposition["body"]
    async with ctx.sessions() as session:
        assert (await session.get(MatchRequest, d.id)).status == RequestStatus.MATCHING
    assert ("expirer_a", {"match_id": str(m.id)}) in await taches_en_attente(ctx)


async def test_le_classement_ne_voit_ni_nom_ni_entreprise(ctx, client):
    s = brancher(ctx)
    await _cercle(ctx)
    a = await adherent(ctx, first_name="Camille")
    await _chercher(ctx, await demande_ouverte(ctx, a.id, CFO))
    [classement] = s.appels("classement")
    contenu = classement.system + classement.messages[0].content
    for f in demo.CERCLE:
        for terme in (f.prenom, f.nom, f.entreprise, f.phone[-6:]):
            assert not profil.fuite(contenu, [terme]), terme
    assert "DONNEES_EXTERNES" in contenu        # chaque fiche est citée, pas mêlée à la consigne


async def test_filtres_de_langue(ctx):
    brancher(ctx)
    cercle = await _cercle(ctx)
    neerlandophone = await adherent(ctx, langue="nl")
    retenus = await _candidats(ctx, neerlandophone)
    assert retenus and all("nl" in cercle[p].languages for p in retenus)
    assert HANNAH not in retenus and MARC not in retenus


async def test_ordre_semantique(ctx):
    brancher(ctx)
    await _cercle(ctx)
    a = await adherent(ctx)
    assert (await _candidats(ctx, a, "cybersécurité des PME et conformité NIS2"))[0] == "32499000113"
    assert (await _candidats(ctx, a, "pactes d'actionnaires et cessions d'entreprises"))[0] == MARC


async def test_filtres_stricts(ctx):
    """Pause, admin, accord retiré, déjà présentés, réservé, plafond de trois jours."""
    brancher(ctx)
    cercle = await _cercle(ctx)
    a = await adherent(ctx, languages=["fr", "nl", "en"])
    tous = set(await _candidats(ctx, a))
    assert len(tous) == ctx.settings.match_candidates

    async with ctx.sessions() as session:
        await session.execute(update(Member).where(Member.phone == SOPHIE)
                              .values(status=MemberStatus.PAUSED))
        await session.execute(update(Member).where(Member.phone == PIETER).values(is_admin=True))
        await membres.consentir(session, cercle[MARC].id, ConsentKind.ANONYMIZED_SHARING,
                                accorde=False, version="test", source="test")
        b1, b2, b3 = cercle["32499000104"], cercle["32499000105"], cercle["32499000106"]
        hier = maintenant() - timedelta(days=1)
        session.add_all([
            # Déjà mis en relation avec A (n'importe quel statut, n'importe quel sens).
            Match(id=uuid.uuid4(), code="AAA1", member_a_id=b1.id, member_b_id=a.id,
                  status=MatchStatus.DECLINED_B, score=80, reason_a="-", reason_b="-",
                  preview_a="-", preview_b="-"),
            # Réservé : proposé à quelqu'un d'autre, en attente.
            Match(id=uuid.uuid4(), code="AAA2", member_a_id=cercle["32499000107"].id,
                  member_b_id=b2.id, status=MatchStatus.PROPOSED_A, score=80, reason_a="-",
                  reason_b="-", preview_a="-", preview_b="-"),
            # Sollicité hier (plafond : une sollicitation tous les trois jours).
            Match(id=uuid.uuid4(), code="AAA3", member_a_id=cercle["32499000108"].id,
                  member_b_id=b3.id, status=MatchStatus.DECLINED_B, score=80, reason_a="-",
                  reason_b="-", preview_a="-", preview_b="-", proposed_b_at=hier),
        ])
        await session.commit()
    restants = set(await _candidats(ctx, a))
    exclus = {SOPHIE, PIETER, MARC, "32499000104", "32499000105", "32499000106"}
    assert not restants & exclus
    # « Proposé à A » ne réserve que B, pas A : 32499000107 reste candidat.
    assert "32499000107" in restants


async def test_sous_le_seuil_on_le_dit_franchement(ctx, client):
    s = brancher(ctx)
    # Personne du type demandé : le classement ne rend rien, sauf une piste.
    s.regle("classement", classer(piste="Un réseau de business angels comme BeAngels."))
    await _cercle(ctx)
    a = await adherent(ctx)
    d = await demande_ouverte(ctx, a.id, CFO)
    await _chercher(ctx, d)
    assert await _matchs(ctx) == []
    [message] = await sortants(client)
    assert message["body"] == t("pas_de_match", "fr", piste=t(
        "piste", "fr", piste="Un réseau de business angels comme BeAngels."))
    async with ctx.sessions() as session:
        assert (await session.get(MatchRequest, d.id)).status == RequestStatus.OPEN


async def test_sans_bon_match_le_plus_proche_annonce_comme_tel(ctx, client):
    s = brancher(ctx)
    s.regle("classement", classer("levées de fonds seed", verdict="proche",
                                  manque="pas spécialisée seed"))
    cercle = await _cercle(ctx)
    a = await adherent(ctx)
    d = await demande_ouverte(ctx, a.id, CFO)
    await _chercher(ctx, d)
    [m] = await _matchs(ctx)
    assert (m.status, m.member_b_id) == (MatchStatus.PROPOSED_A, cercle[SOPHIE].id)
    [proposition] = await sortants(client)
    assert proposition["body"].startswith("Je n'ai pas encore exactement le profil")
    assert "je garde votre demande ouverte" in proposition["body"]
    assert "Demandez-moi" in proposition["body"]
    assert [b["id"] for b in proposition["buttons"]] == [f"a:oui:{m.code}", f"a:non:{m.code}"]


async def test_le_plus_proche_seulement_a_la_premiere_recherche(ctx, client):
    s = brancher(ctx)
    s.regle("classement", classer("levées de fonds seed", verdict="proche",
                                  manque="pas spécialisée seed"))
    await _cercle(ctx)
    a = await adherent(ctx)
    await _chercher(ctx, await demande_ouverte(ctx, a.id, CFO), premiere=False)
    assert await _matchs(ctx) == [] and await sortants(client) == []


async def test_recherche_suivante_silencieuse(ctx, client):
    brancher(ctx)
    await _cercle(ctx)
    a = await adherent(ctx)
    await _chercher(ctx, await demande_ouverte(ctx, a.id, CFO), premiere=False)
    assert await sortants(client) == []


async def test_un_texte_qui_trahirait_b_ecarte_le_candidat(ctx, client):
    s = brancher(ctx)
    sophie_trahie = classer("levées de fonds seed", raison_a="Sophie a mené plusieurs levées.")

    def regle(demande):
        sortie = sophie_trahie(demande)
        sortie["classement"] += classer("Horizon Europe")(demande)["classement"]
        return sortie

    s.regle("classement", regle)
    cercle = await _cercle(ctx)
    a = await adherent(ctx, languages=["fr", "en"])
    await _chercher(ctx, await demande_ouverte(ctx, a.id, CFO))
    [m] = await _matchs(ctx)
    assert m.member_b_id == cercle[HANNAH].id      # Sophie écartée malgré son meilleur score


async def test_un_candidat_inconnu_ou_un_verdict_absurde_est_ignore(ctx, client):
    s = brancher(ctx)
    textes = {"raison_a": "x", "raison_b": "x", "apercu_a": "x", "apercu_b": "x", "manque": ""}
    s.regle("classement", {"classement": [
        {"candidat": "C99", "verdict": "exact", "lien": "expert", **textes},
        {"candidat": "C1", "verdict": "peut-être", "lien": "expert", **textes},
        {"candidat": "C2", "verdict": "exact", "lien": "ami", **textes}], "piste": ""})
    await _cercle(ctx)
    a = await adherent(ctx)
    await _chercher(ctx, await demande_ouverte(ctx, a.id, CFO))
    assert await _matchs(ctx) == []


async def test_classement_en_panne_la_tache_est_rejouee(ctx, client):
    s = brancher(ctx)
    s.pannes.add("classement")
    await _cercle(ctx)
    a = await adherent(ctx)
    d = await demande_ouverte(ctx, a.id, CFO)
    async with ctx.sessions() as session:
        from bering.services import taches
        await taches.chercher(session, d.id, premiere=True)
        await session.commit()
    await ctx.travailleur.vider()
    async with ctx.sessions() as session:
        job = (await session.execute(select(Job).where(Job.kind == "chercher"))).scalar_one()
    assert (job.status, job.attempts) == (JobStatus.QUEUED, 1)
    assert await sortants(client) == []          # rien dit à A sur une panne


async def test_sans_vecteurs_le_matching_tourne_quand_meme(ctx, client):
    s = brancher(ctx)
    s.vecteurs = False
    s.regle("classement", classer("levées de fonds seed"))
    await _cercle(ctx, vecteurs=False)
    a = await adherent(ctx)
    await _chercher(ctx, await demande_ouverte(ctx, a.id, CFO))
    assert len(await _matchs(ctx)) == 1


async def test_un_profil_complete_revoit_les_demandes_ouvertes(ctx, client):
    s = brancher(ctx)
    cercle = await _cercle(ctx)
    a = await adherent(ctx)
    d = await demande_ouverte(ctx, a.id, CFO)
    await matching.plonger(ctx, {"member_id": str(cercle[SOPHIE].id)})
    assert ("chercher", {"request_id": str(d.id), "premiere": False}) in await taches_en_attente(ctx)
    assert s.vecteurs


async def test_demande_vague_les_pistes_sans_griller_de_carte(ctx, client):
    s = brancher(ctx)
    s.regle("classement", classer("levées de fonds seed", lien="investisseur",
                                  apercu_b="Une spécialiste des levées seed"))
    cercle = await _cercle(ctx)
    a = await adherent(ctx)
    async with ctx.sessions() as session:
        d = MatchRequest(id=uuid.uuid4(), member_id=a.id, status=RequestStatus.DRAFT,
                         body="Développer mon entreprise", clarifications=1)
        session.add(d)
        await session.commit()
    await matching.explorer(ctx, {"request_id": str(d.id)})
    [message] = await sortants(client)
    assert message["body"] == t("pistes", "fr",
                                lignes="• Un investisseur : Une spécialiste des levées seed")
    assert not message["buttons"]
    [appel] = s.appels("classement")
    assert "demande VAGUE" in appel.system
    # Rien de réservé ni de sollicité : Sophie reste candidate pour les autres.
    assert await _matchs(ctx) == []
    assert SOPHIE in await _candidats(ctx, a)
    assert cercle[SOPHIE].id
    async with ctx.sessions() as session:
        assert (await session.get(MatchRequest, d.id)).status == RequestStatus.DRAFT


async def test_demande_vague_sans_piste_on_demande_le_type(ctx, client):
    brancher(ctx)
    await _cercle(ctx)
    a = await adherent(ctx)
    async with ctx.sessions() as session:
        d = MatchRequest(id=uuid.uuid4(), member_id=a.id, status=RequestStatus.DRAFT,
                         body="Développer mon entreprise", clarifications=1)
        session.add(d)
        await session.commit()
    await matching.explorer(ctx, {"request_id": str(d.id)})
    assert [m["body"] for m in await sortants(client)] == [t("pistes_aucune", "fr")]
