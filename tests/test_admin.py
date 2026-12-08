"""Les commandes de l'équipe sur WhatsApp : lues sans modèle, gardées dans `admin_actions`."""
from __future__ import annotations

from sqlalchemy import select

from bering.db.models import (
    AdminAction,
    Consent,
    LlmCall,
    Match,
    Member,
    MemberStatus,
    MemberType,
)
from bering.services import admin, reglages
from tests.conftest import ADMIN, adherent, ecrire, equipe, sortants
from tests.faux import brancher
from tests.test_opt_in import _proposition


async def _commande(ctx, client, texte: str, **options) -> str:
    await ecrire(client, texte, tel=ADMIN, nom="Alex", **options)
    await ctx.travailleur.vider()
    return (await sortants(client, ADMIN))[-1]["body"]


async def test_un_admin_ne_passe_ni_par_l_accord_ni_par_le_modele(ctx, client):
    s = brancher(ctx)
    await equipe(ctx)
    assert await _commande(ctx, client, "Bonjour") == admin.AIDE
    async with ctx.sessions() as session:
        assert (await session.execute(select(Consent))).first() is None
        assert (await session.execute(select(LlmCall))).first() is None
    assert not s.demandes


async def test_ajouter_type_pause_reprise_fiche(ctx, client):
    await equipe(ctx)
    reponse = await _commande(ctx, client, "ajouter +32 475 11 22 33 Jeanne Dupont nl accord")
    assert reponse.startswith("Membre ajouté : Jeanne Dupont (+32475112233).")
    async with ctx.sessions() as session:
        m = (await session.execute(select(Member).where(Member.phone == "32475112233"))).scalar_one()
        [accord] = (await session.execute(select(Consent))).scalars().all()
    assert (m.preferred_language, m.languages, accord.kind.value) == ("nl", ["nl"],
                                                                      "contact_whatsapp")

    assert await _commande(ctx, client, "type 0475112233 expert") == \
        "Jeanne Dupont est maintenant expert."
    assert (await _commande(ctx, client, "pause +32475112233")).endswith("plus de propositions vers lui.")
    async with ctx.sessions() as session:
        m = await session.get(Member, m.id)
        assert (m.member_type, m.status) == (MemberType.EXPERT, MemberStatus.PAUSED)
    assert await _commande(ctx, client, "reprise +32475112233") == "Jeanne Dupont est de nouveau actif."
    assert (await _commande(ctx, client, "fiche +32475112233")).startswith(
        "Jeanne Dupont (+32475112233) — actif, expert")
    assert await _commande(ctx, client, "type +32499999999 expert") == "Aucun membre pour +32499999999."
    async with ctx.sessions() as session:
        actions = (await session.execute(select(AdminAction.action).order_by(AdminAction.id))
                   ).scalars().all()
    assert actions == ["ajouter_membre", "changer_type", "pause", "reprise"]


async def test_validation_on_off(ctx, client):
    await equipe(ctx)
    assert (await _commande(ctx, client, "validation")).startswith("Validation activée")
    assert (await _commande(ctx, client, "validation off")).startswith("Validation désactivée")
    async with ctx.sessions() as session:
        assert await reglages.validation_admin(session, True) is False


async def test_attente_et_stats(ctx, client):
    _s, _a, _d, m = await _proposition(ctx, client)
    await ecrire(client, "Oui", bouton=f"a:oui:{m.code}")
    await ctx.travailleur.vider()
    assert await _commande(ctx, client, "attente") == (
        f"À valider :\n• {m.code} — Camille Durand → Sophie Lambert (score 85)")
    stats = await _commande(ctx, client, "stats")
    assert "Demandes : en_cours 1" in stats and "Propositions : attente_admin 1" in stats


async def test_repondre_en_citant_la_validation(ctx, client):
    _s, _a, _d, m = await _proposition(ctx, client)
    await ecrire(client, "Oui", bouton=f"a:oui:{m.code}")
    await ctx.travailleur.vider()
    [validation] = await sortants(client, ADMIN)
    reponse = await _commande(ctx, client, "plutôt quelqu'un de Gand", cite=validation["wamid"])
    assert reponse.startswith(f"Commentaire noté sur {m.code}.")
    reponse = await _commande(ctx, client, "❌ trop loin", cite=validation["wamid"])
    assert reponse.startswith(f"❌ {m.code} refusée")
    async with ctx.sessions() as session:
        x = (await session.execute(select(Match))).scalar_one()
    assert x.admin_comment == "trop loin"


async def test_code_inconnu(ctx, client):
    await equipe(ctx)
    await adherent(ctx)
    assert await _commande(ctx, client, "✅ ZZZZ") == "Aucune proposition « ZZZZ »."
    assert await _commande(ctx, client, "ok") == "Quel code ? (« ✅ K7M2 »)"
