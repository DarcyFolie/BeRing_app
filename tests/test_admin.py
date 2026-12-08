"""Les commandes de l'équipe sur WhatsApp : lues sans modèle, gardées dans `admin_actions`."""
from __future__ import annotations

import uuid

from sqlalchemy import select

from bering.core.temps import maintenant
from bering.db.models import (
    AdminAction,
    Consent,
    ConsentKind,
    Feedback,
    LlmCall,
    Match,
    MatchRequest,
    MatchStatus,
    Member,
    MemberProfile,
    MemberStatus,
    MemberType,
    Message,
    RequestStatus,
)
from bering.services import admin, effacement, membres, reglages
from tests.conftest import ADMIN, NUMERO, adherent, ecrire, equipe, sortants, taches_faites
from tests.faux import brancher
from tests.test_matching import SOPHIE
from tests.test_opt_in import _clic, _proposition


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


async def _chez_b(ctx, client) -> Match:
    """Camille (A) a dit oui, l'équipe a validé : la proposition attend Sophie (B)."""
    _s, _a, _d, m = await _proposition(ctx, client)
    await _clic(ctx, client, f"a:oui:{m.code}")
    assert (await _commande(ctx, client, f"✅ {m.code}")).startswith(f"✅ {m.code}")
    async with ctx.sessions() as session:
        m = await session.get(Match, m.id)
    assert m.status == MatchStatus.PROPOSED_B
    return m


async def test_effacer_demande_confirmation_puis_efface(ctx, client):
    m = await _chez_b(ctx, client)
    async with ctx.sessions() as session:
        await membres.consentir(session, m.member_b_id, ConsentKind.ANONYMIZED_SHARING,
                                accorde=True, version="test", source="test")
        await session.commit()

    reponse = await _commande(ctx, client, "effacer +32 470 12 34 56")
    assert reponse.startswith("Effacer DÉFINITIVEMENT les données de Camille Durand (+32470123456)")
    async with ctx.sessions() as session:
        assert (await session.execute(select(Member).where(Member.phone == NUMERO))
                ).scalar_one().status == MemberStatus.ACTIVE

    reponse = await _commande(ctx, client, f"effacer +{NUMERO} confirmer")
    assert reponse.startswith(f"Données de +{NUMERO} effacées :")
    assert "1 demande(s), 1 proposition(s) en cours annulée(s)" in reponse
    async with ctx.sessions() as session:
        a = (await session.execute(select(Member).where(Member.phone == NUMERO))).scalar_one()
        assert (a.status, a.first_name, a.last_name) == (MemberStatus.DELETED, None, None)
        assert (await session.execute(select(Message).where(Message.member_id == a.id))
                ).first() is None
        assert (await session.execute(select(MatchRequest))).first() is None
        assert await session.get(MemberProfile, a.id) is None
        x = await session.get(Match, m.id)
        assert (x.status, x.reason_a, x.preview_a, x.request_id) == (
            MatchStatus.CANCELLED, effacement.EFFACE, effacement.EFFACE, None)
        for genre in ConsentKind:
            assert await membres.consentement_actuel(session, a.id, genre) is False
        # Les validations qui le nommaient ne restent pas chez l'équipe.
        chez_l_equipe = [x.body or "" for x in (await session.execute(
            select(Message).join(Member, Member.id == Message.member_id)
            .where(Member.is_admin.is_(True)))).scalars()]
        assert chez_l_equipe and not any("Camille" in b for b in chez_l_equipe)
        actions = (await session.execute(select(AdminAction.action))).scalars().all()
    assert "effacer" in actions
    # Sophie attendait de répondre : elle est prévenue.
    assert (await sortants(client, SOPHIE))[-1]["body"].startswith(
        "La personne n'a finalement plus besoin de cet échange")

    assert await _commande(ctx, client, f"effacer +{NUMERO} confirmer") == \
        f"Les données de +{NUMERO} sont déjà effacées."


async def test_effacer_b_relance_la_recherche_de_a(ctx, client):
    m = await _chez_b(ctx, client)
    reponse = await _commande(ctx, client, f"effacer +{SOPHIE} confirmer")
    assert "1 proposition(s) en cours annulée(s)" in reponse
    async with ctx.sessions() as session:
        d = await session.get(MatchRequest, m.request_id)
    assert d.status == RequestStatus.OPEN
    # La recherche est repartie (et n'a trouvé personne d'autre : rien n'est parti chez A).
    assert {"request_id": str(d.id), "premiere": False} in await taches_faites(ctx, "chercher")


async def test_un_admin_ne_s_efface_pas(ctx, client):
    await equipe(ctx)
    assert (await _commande(ctx, client, f"effacer +{ADMIN} confirmer")).startswith(
        "Un membre de l'équipe ne s'efface pas ici")


async def test_fiche_avec_retours_et_memoire_et_stats(ctx, client):
    await equipe(ctx)
    a = await adherent(ctx, first_name="Camille")
    b = await adherent(ctx, "32470000001", first_name="Jeanne")
    async with ctx.sessions() as session:
        for note, commentaire in ((5, "Très utile, merci"), (4, None)):
            x = Match(id=uuid.uuid4(), code=uuid.uuid4().hex[:4].upper(), member_a_id=b.id,
                      member_b_id=a.id, status=MatchStatus.INTRODUCED, score=80, reason_a="-",
                      reason_b="-", preview_a="-", preview_b="-", introduced_at=maintenant())
            session.add(x)
            await session.flush()
            session.add(Feedback(id=uuid.uuid4(), match_id=x.id, member_id=b.id,
                                 token_hash=uuid.uuid4().hex, expires_at=maintenant(),
                                 answered_at=maintenant(), happened=True, rating=note,
                                 comment=commentaire))
        pa = await session.get(MemberProfile, a.id) or MemberProfile(member_id=a.id)
        pa.memory = "- Prépare une levée seed."
        session.add(pa)
        await session.commit()

    fiche = await _commande(ctx, client, f"fiche +{NUMERO}")
    assert "Retours reçus : 2 (2 rencontre(s) confirmée(s), 4,5/5)" in fiche
    assert "• « Très utile, merci »" in fiche
    assert "Mémoire : - Prépare une levée seed." in fiche
    stats = await _commande(ctx, client, "stats")
    assert "Retours : 2 demandés, 2 reçus, 2 rencontres confirmées, note moyenne 4,5/5" in stats
    assert "Propositions proactives sur 30 jours : 0" in stats
