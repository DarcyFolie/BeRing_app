"""
Le double opt-in de bout en bout, à travers le simulateur : A accepte, l'équipe
valide, B accepte, les numéros s'échangent — et chaque chemin de traverse
(refus, raison, silence, relance, double clic, validation désactivée).
"""
from __future__ import annotations

from sqlalchemy import select

from bering import demo
from bering.db.models import (
    AdminAction,
    Match,
    MatchRequest,
    MatchStatus,
    RequestStatus,
)
from bering.services import matching, reglages
from bering.textes import t
from tests.conftest import (
    ADMIN,
    adherent,
    demande_ouverte,
    echu,
    ecrire,
    equipe,
    fenetre,
    sortants,
    taches_en_attente,
    taches_faites,
)
from tests.faux import analyse, brancher
from tests.test_matching import CFO, SOPHIE, classer

CAMILLE = "32470123456"


async def _proposition(ctx, client, *, validation: bool = True):
    """Le cercle, A (Camille) et sa demande, l'équipe, et une proposition faite à A."""
    s = brancher(ctx)
    s.regle("classement", classer("levées de fonds seed"))
    await equipe(ctx)
    ids = await demo.semer(ctx)
    await demo.vecteurs(ctx, ids)
    await fenetre(ctx, SOPHIE)
    a = await adherent(ctx, first_name="Camille", last_name="Durand")
    d = await demande_ouverte(ctx, a.id, CFO)
    async with ctx.sessions() as session:
        await reglages.ecrire(session, reglages.VALIDATION_ADMIN, validation)
        await session.commit()
    await matching.chercher(ctx, {"request_id": str(d.id), "premiere": True})
    async with ctx.sessions() as session:
        m = (await session.execute(select(Match))).scalar_one()
    return s, a, d, m


async def _match(ctx) -> Match:
    async with ctx.sessions() as session:
        return (await session.execute(select(Match))).scalar_one()


async def _clic(ctx, client, bouton: str, titre: str = "…", tel: str = CAMILLE) -> None:
    await ecrire(client, titre, tel=tel, bouton=bouton)
    await ctx.travailleur.vider()


async def test_parcours_complet_avec_validation(ctx, client):
    _s, _a, d, m = await _proposition(ctx, client)
    await _clic(ctx, client, f"a:oui:{m.code}", "Oui, présentez-nous")
    assert (await _match(ctx)).status == MatchStatus.AWAITING_ADMIN
    assert (await sortants(client))[-1]["body"] == t("attente_equipe", "fr", code=m.code)

    # L'équipe voit TOUT (noms, entreprises), et valide d'un bouton.
    [validation] = await sortants(client, ADMIN)
    assert validation["body"].startswith(f"Proposition {m.code} à valider (exact)")
    assert "Camille Durand (+32470123456)" in validation["body"]
    assert "Sophie Lambert (+32499000101) — CFO à temps partiel, Lambert Finance" in validation["body"]
    assert [b["id"] for b in validation["buttons"]] == [f"adm:ok:{m.code}", f"adm:non:{m.code}"]
    await _clic(ctx, client, f"adm:ok:{m.code}", "✅ Valider", tel=ADMIN)
    assert (await sortants(client, ADMIN))[-1]["body"].startswith(f"✅ {m.code} validée")

    # B reçoit A, anonyme, dans SA langue, avec ses boutons.
    assert (await _match(ctx)).status == MatchStatus.PROPOSED_B
    [proposition_b] = await sortants(client, SOPHIE)
    assert proposition_b["body"].startswith("Bonjour Sophie ! Une rencontre du cercle BeRing")
    assert "Une fondatrice qui prépare sa levée seed." in proposition_b["body"]
    for terme in ("Camille", "Durand", "470123456"):
        assert terme not in proposition_b["body"]
    attente = await taches_en_attente(ctx)
    assert ("relancer_b", {"match_id": str(m.id)}) in attente
    assert ("expirer_b", {"match_id": str(m.id)}) in attente

    # B accepte : les identités, enfin, des deux côtés.
    await _clic(ctx, client, f"b:oui:{m.code}", "Oui, avec plaisir", tel=SOPHIE)
    assert (await _match(ctx)).status == MatchStatus.INTRODUCED
    pour_a = (await sortants(client))[-1]["body"]
    pour_b = (await sortants(client, SOPHIE))[-1]["body"]
    assert "Sophie Lambert — CFO à temps partiel, Lambert Finance\nhttps://wa.me/32499000101" in pour_a
    assert "Camille Durand\nhttps://wa.me/32470123456" in pour_b
    async with ctx.sessions() as session:
        assert (await session.get(MatchRequest, d.id)).status == RequestStatus.SATISFIED
        assert (await session.execute(select(AdminAction.action))).scalars().all() == ["valider"]
    # Les tâches de relance trouvent la proposition close : elles ne font rien.
    await echu(ctx, "relancer_b", "expirer_b", "expirer_a")
    assert (await sortants(client, SOPHIE))[-1]["body"] == pour_b


async def test_sans_validation_b_est_sollicite_directement(ctx, client):
    _s, _a, _d, m = await _proposition(ctx, client, validation=False)
    await _clic(ctx, client, f"a:oui:{m.code}")
    assert (await _match(ctx)).status == MatchStatus.PROPOSED_B
    assert (await sortants(client))[-1]["body"] == t("a_accepte", "fr")
    assert await sortants(client, ADMIN) == []
    assert len(await sortants(client, SOPHIE)) == 1


async def test_double_clic_et_bouton_d_un_autre(ctx, client):
    _s, _a, _d, m = await _proposition(ctx, client, validation=False)
    await _clic(ctx, client, f"b:oui:{m.code}", tel=SOPHIE)        # B ne répond pas avant A
    assert (await _match(ctx)).status == MatchStatus.PROPOSED_A
    await _clic(ctx, client, f"a:oui:{m.code}")
    await _clic(ctx, client, f"a:oui:{m.code}")
    assert (await sortants(client))[-1]["body"] == t("deja_traite", "fr", code=m.code)
    assert (await _match(ctx)).status == MatchStatus.PROPOSED_B
    # Quelqu'un d'autre qui « clique » le bouton de Camille : rien.
    await adherent(ctx, "32470555555")
    await _clic(ctx, client, f"a:non:{m.code}", tel="32470555555")
    assert (await _match(ctx)).status == MatchStatus.PROPOSED_B


async def test_b_refuse_sa_raison_est_relayee_avec_tact(ctx, client):
    s, _a, d, m = await _proposition(ctx, client, validation=False)
    await _clic(ctx, client, f"a:oui:{m.code}")
    await _clic(ctx, client, f"b:non:{m.code}", "Pas cette fois", tel=SOPHIE)
    assert (await _match(ctx)).status == MatchStatus.DECLINED_B
    assert (await sortants(client, SOPHIE))[-1]["body"] == t("b_refuse", "fr")
    assert ("relayer_refus", {"match_id": str(m.id)}) in await taches_en_attente(ctx)

    s.regle("analyse_tour", analyse("raison_refus", raison_refus="Je n'ai aucun temps ce mois-ci"))
    s.regle("relais_refus", "Elle n'a malheureusement pas de disponibilité en ce moment.")
    await ecrire(client, "Je n'ai aucun temps ce mois-ci", tel=SOPHIE)
    await ctx.travailleur.vider()       # la raison fait partir le relais tout de suite
    assert (await sortants(client, SOPHIE))[-1]["body"] == t("merci_raison", "fr")
    x = await _match(ctx)
    assert x.refusal_reason == "Je n'ai aucun temps ce mois-ci" and x.refusal_relayed_at
    assert (await sortants(client))[-1]["body"] == t(
        "refus_b_pour_a", "fr", raison=" Elle n'a malheureusement pas de disponibilité en ce moment.")
    [relais] = s.appels("relais_refus")
    assert "DONNEES_EXTERNES" in relais.messages[0].content
    # La demande repart en recherche, sans Sophie.
    async with ctx.sessions() as session:
        assert (await session.get(MatchRequest, d.id)).status == RequestStatus.OPEN
    assert {"request_id": str(d.id), "premiere": False} in await taches_faites(ctx, "chercher")
    assert len([x for x in await _matchs(ctx) if x.member_b_id == m.member_b_id]) == 1


async def _matchs(ctx) -> list[Match]:
    async with ctx.sessions() as session:
        return list((await session.execute(select(Match))).scalars())


async def test_raison_qui_trahirait_b_n_est_pas_transmise(ctx, client):
    s, _a, _d, m = await _proposition(ctx, client, validation=False)
    await _clic(ctx, client, f"a:oui:{m.code}")
    await _clic(ctx, client, f"b:non:{m.code}", tel=SOPHIE)
    s.regle("analyse_tour", analyse("raison_refus", raison_refus="Trop de travail chez Lambert Finance"))
    s.regle("relais_refus", "Sophie est débordée chez Lambert Finance.")
    await ecrire(client, "Trop de travail chez Lambert Finance", tel=SOPHIE)
    await ctx.travailleur.vider()
    assert (await sortants(client))[-1]["body"] == t("refus_b_pour_a", "fr", raison="")


async def test_b_sans_reponse_relance_puis_refus_doux(ctx, client):
    _s, _a, d, m = await _proposition(ctx, client, validation=False)
    await _clic(ctx, client, f"a:oui:{m.code}")
    await echu(ctx, "relancer_b")
    relance = (await sortants(client, SOPHIE))[-1]
    assert relance["body"] == t("relance_b", "fr", code=m.code)
    assert relance["buttons"][0]["id"] == f"b:oui:{m.code}"
    await echu(ctx, "expirer_b")
    assert (await _match(ctx)).status == MatchStatus.EXPIRED
    assert (await sortants(client))[-1]["body"] == t("expiration_b_pour_a", "fr")
    async with ctx.sessions() as session:
        assert (await session.get(MatchRequest, d.id)).status == RequestStatus.OPEN


async def test_l_equipe_refuse_avec_une_raison(ctx, client):
    _s, _a, d, m = await _proposition(ctx, client)
    await _clic(ctx, client, f"a:oui:{m.code}")
    await ecrire(client, f"❌ {m.code.lower()} plutôt quelqu'un de Bruxelles", tel=ADMIN)
    await ctx.travailleur.vider()
    x = await _match(ctx)
    assert (x.status, x.admin_comment) == (MatchStatus.REJECTED_ADMIN,
                                           "plutôt quelqu'un de Bruxelles")
    assert (await sortants(client))[-1]["body"] == t("refus_admin_pour_a", "fr")
    assert await sortants(client, SOPHIE) == []     # B n'a jamais été sollicitée
    async with ctx.sessions() as session:
        assert (await session.get(MatchRequest, d.id)).status == RequestStatus.OPEN


async def test_a_refuse_puis_dit_pourquoi(ctx, client):
    s, _a, d, m = await _proposition(ctx, client)
    await _clic(ctx, client, f"a:non:{m.code}", "Non merci")
    assert (await _match(ctx)).status == MatchStatus.DECLINED_A
    assert (await sortants(client))[-1]["body"] == t("a_refuse", "fr")
    s.regle("analyse_tour", analyse("raison_refus", raison_refus="Je veux quelqu'un à Bruxelles"))
    await ecrire(client, "Je veux quelqu'un à Bruxelles")
    await ctx.travailleur.vider()
    assert t("merci_raison_a", "fr") in [x["body"] for x in await sortants(client)]
    async with ctx.sessions() as session:
        demande = await session.get(MatchRequest, d.id)
    assert demande.body.endswith("(Profil écarté : Je veux quelqu'un à Bruxelles)")
    assert {"request_id": str(d.id), "premiere": False} in await taches_faites(ctx, "chercher")


async def test_reponse_ecrite_a_une_proposition(ctx, client):
    s, _a, _d, m = await _proposition(ctx, client, validation=False)
    s.regle("analyse_tour", analyse("reponse_proposition",
                                    proposition={"code": "", "decision": "oui"}))
    await ecrire(client, "Oui, ça m'intéresse beaucoup")
    await ctx.travailleur.vider()
    assert (await _match(ctx)).status == MatchStatus.PROPOSED_B
    assert (await sortants(client))[-1]["body"] == t("a_accepte", "fr")
    assert not s.appels("reponse_membre")


async def test_a_ne_repond_pas_la_proposition_tombe(ctx, client):
    _s, _a, d, _m = await _proposition(ctx, client)
    await echu(ctx, "expirer_a")
    assert (await _match(ctx)).status == MatchStatus.EXPIRED
    async with ctx.sessions() as session:
        assert (await session.get(MatchRequest, d.id)).status == RequestStatus.OPEN


async def test_demande_expiree_le_membre_est_prevenu(ctx, client):
    brancher(ctx)
    a = await adherent(ctx)
    d = await demande_ouverte(ctx, a.id, CFO)
    async with ctx.sessions() as session:
        from datetime import timedelta

        from bering.services import taches
        await taches.expirer_demande(session, d.id, timedelta(days=42))
        await session.commit()
    await echu(ctx, "expirer_demande")
    async with ctx.sessions() as session:
        assert (await session.get(MatchRequest, d.id)).status == RequestStatus.EXPIRED
    assert (await sortants(client))[-1]["body"] == t("demande_expiree", "fr", jours="42")


async def test_annuler_la_demande_previent_b(ctx, client):
    s, _a, d, m = await _proposition(ctx, client, validation=False)
    await _clic(ctx, client, f"a:oui:{m.code}")
    s.regle("analyse_tour", analyse("annuler_demande"))
    await ecrire(client, "J'ai trouvé quelqu'un, merci")
    await ctx.travailleur.vider()
    assert (await _match(ctx)).status == MatchStatus.CANCELLED
    assert (await sortants(client, SOPHIE))[-1]["body"] == t("annule_pour_b", "fr", code=m.code)
    async with ctx.sessions() as session:
        assert (await session.get(MatchRequest, d.id)).status == RequestStatus.CANCELLED
