"""
L'inscription par le site vitrine (spécification § 4.1 A, § 7.3) : nom, e-mail,
téléphone, langue, trois accords requis et un facultatif. Le visiteur devient un membre
`prospect`, ses accords sont rangés (source « site »), l'équipe est prévenue (WhatsApp et mail),
et le premier message WhatsApp part :
- par le modèle Meta d'accueil (`WHATSAPP_TEMPLATE_WELCOME`), s'il est approuvé ;
- sinon, le site renvoie vers un lien wa.me : c'est le visiteur qui écrit le
  premier, et la fenêtre de 24 h s'ouvre d'elle-même.

Quand il écrit, ses accords sont déjà là : pas de seconde demande, il est
accueilli comme s'il venait d'accepter (`orchestrateur`).

La réponse au site est la MÊME, qu'il soit nouveau ou déjà membre : le
formulaire ne dit pas qui fait partie du cercle.
"""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Any
from urllib.parse import quote

from sqlalchemy import select

from bering.contexte import Contexte
from bering.core import telephone
from bering.core.temps import maintenant
from bering.db.models import ConsentKind, Direction, Member, MemberStatus, Message
from bering.jobs import file
from bering.services import admin, courriel, envoi, membres
from bering.textes import t
from bering.whatsapp.client import ErreurWhatsApp

logger = logging.getLogger(__name__)

TACHE = "bienvenue_site"
# Sans ces trois-là, BeRing ne peut pas servir : le formulaire les exige.
ACCORDS = (ConsentKind.PROFILE_AND_CALLS, ConsentKind.ANONYMIZED_SHARING,
           ConsentKind.WHATSAPP_CONTACT)
# Facultatif : un refus est rangé aussi, et ses notes ne comptent pas dans les
# moyennes (`retours.agregats`).
FACULTATIFS = (ConsentKind.AGGREGATED_FEEDBACK,)


@dataclass(frozen=True)
class Inscrit:
    prenom: str
    nom: str
    email: str
    numero: str          # déjà normalisé (E.164 sans « + »)
    langue: str
    version: str         # la version des textes d'accord affichés par le site
    # Les accords facultatifs acceptés (les obligatoires le sont toujours).
    facultatifs: frozenset[ConsentKind] = frozenset(FACULTATIFS)


def lien_whatsapp(ctx: Contexte, langue: str) -> str | None:
    """Le lien wa.me vers BeRing, avec un premier mot déjà écrit."""
    numero = ctx.settings.whatsapp_business_number.strip()
    if not numero:
        return None
    try:
        numero = telephone.normaliser(numero)
    except telephone.NumeroInvalide:
        return None
    return f"https://wa.me/{numero}?text={quote(t('premier_mot_site', langue))}"


async def inscrire(ctx: Contexte, inscrit: Inscrit) -> None:
    async with ctx.sessions() as session:
        m = await membres.trouver_ou_creer(session, inscrit.numero, source="site")
        m = await session.get(Member, m.id, with_for_update=True)
        assert m is not None
        if m.is_admin or m.status in (MemberStatus.ACTIVE, MemberStatus.PAUSED):
            await session.commit()
            return                                   # déjà du cercle : rien ne change
        if m.status == MemberStatus.DELETED:
            await admin.alerter(ctx, session, f"Inscription par le site d'un ancien membre "
                                              f"supprimé (+{m.phone}) : rien n'a été fait.")
            await session.commit()
            await _prevenir_equipe(ctx)
            return
        # Ce que l'équipe a déjà posé (« ajouter ») ne s'écrase pas.
        m.first_name = m.first_name or inscrit.prenom
        m.last_name = m.last_name or inscrit.nom
        m.email = m.email or inscrit.email
        m.preferred_language = m.preferred_language or inscrit.langue
        m.languages = sorted(set(m.languages or []) | {inscrit.langue})
        for genre in ACCORDS + FACULTATIFS:
            await membres.consentir(session, m.id, genre,
                                    accorde=genre in ACCORDS or genre in inscrit.facultatifs,
                                    version=f"site-{inscrit.version}", source="site")
        await admin.alerter(ctx, session, f"Nouvelle inscription par le site : "
                                          f"{membres.nom_complet(m)} (+{m.phone}), "
                                          f"{inscrit.langue.upper()}.")
        await file.ajouter(session, TACHE, {"member_id": str(m.id)},
                           dedup_key=f"{TACHE}:{m.id}", concurrency_key=f"membre:{m.id}")
        await file.ajouter(session, courriel.TACHE, {"member_id": str(m.id)},
                           dedup_key=f"{courriel.TACHE}:{m.id}")
        await session.commit()
    await _prevenir_equipe(ctx)


async def _prevenir_equipe(ctx: Contexte) -> None:
    async with ctx.sessions() as session:
        equipe = await membres.admins_en_base(session, ctx.admins)
        await session.commit()
    for a in equipe:
        await envoi.expedier(ctx, a.id)


async def accueillir(ctx: Contexte, payload: dict[str, Any]) -> None:
    """Gestionnaire de `bienvenue_site` : le modèle d'accueil, une fois par jour au plus."""
    nom = ctx.settings.whatsapp_template_welcome.strip()
    if not nom or ctx.whatsapp is None:
        return            # le site a donné le lien wa.me : on attend qu'il écrive
    membre_id = uuid.UUID(payload["member_id"])
    async with ctx.sessions() as session:
        m = await session.get(Member, membre_id)
        if m is None or m.status != MemberStatus.PROSPECT:
            return
        deja = (await session.execute(
            select(Message.id).where(Message.member_id == m.id,
                                     Message.direction == Direction.OUT,
                                     Message.kind == "template",
                                     Message.created_at > maintenant() - timedelta(hours=24))
            .limit(1))).scalar_one_or_none()
        a_ecrit = (await session.execute(
            select(Message.id).where(Message.member_id == m.id, Message.direction == Direction.IN)
            .limit(1))).scalar_one_or_none()
        await session.commit()
    if deja is not None or a_ecrit is not None:
        return            # déjà invité aujourd'hui, ou il nous a écrit entre-temps
    langue = membres.langue(m)
    prenom = m.first_name or ""
    try:
        await envoi.envoyer_modele(
            ctx, m.id, nom, envoi.LANGUE_MODELE.get(langue, "fr"),
            [{"type": "body", "parameters": [{"type": "text", "text": prenom or "👋"}]}],
            resume=t("modele_accueil", langue, prenom=prenom or "👋"))
    except ErreurWhatsApp as exc:
        if exc.passagere:
            raise                    # la file réessaie
        logger.warning("[inscription] Modèle d'accueil refusé par Meta (code %s).", exc.code)
    except envoi.EnvoiImpossible as exc:
        logger.warning("[inscription] Modèle d'accueil impossible : %s.", exc)
