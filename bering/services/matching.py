"""
Le matching (spécification § 6) : pour une demande OUVERTE, trouver qui peut
vraiment aider — ou dire franchement qu'on n'a personne.

1. **Filtres stricts, en SQL** : membre actif, pas admin, une langue commune,
   jamais mis en relation avec A (dans un sens ou l'autre), pas déjà réservé
   par une proposition en cours, pas sollicité ni présenté depuis moins de
   `cap_days` jours (la rareté, § 9), accord de partage anonymisé en vigueur,
   profil suffisant.
2. **Recherche sémantique** : les candidats rangés par distance cosinus entre
   ce qu'ils APPORTENT et ce que la demande CHERCHE.
3. **Classement par le modèle** sur des fiches SANS nom ni entreprise : un
   VERDICT (« exact » : le type demandé et toutes les précisions ; « proche » :
   le type demandé, une précision manque ; « angle » : un autre type, qui fait
   pourtant avancer le même problème), le lien (client, expert,
   investisseur…), une raison pour A, une raison pour B, et l'aperçu anonyme
   de chacun écrit dans la langue de l'autre. Le type de personne demandé est
   un critère DUR : un autre type n'est jamais qu'un « angle ».
4. **Décision** : un « exact » est proposé ; sinon, à la première recherche
   seulement, le « proche », puis l'« angle », annoncé comme tel ; sinon, on le
   dit à A, avec deux sources externes au plus (`services/renvois.py`).
5. **Sources externes**, une fois par demande : quand personne ne convient,
   quand la proposition n'a pas abouti et qu'il n'y a personne d'autre, ou tout
   de suite si la demande ne peut pas attendre (urgence, métier réglementé).

Chaque texte écrit par le modèle passe la garde d'anonymat (`profil.fuite`)
avant de partir : un candidat dont la raison trahirait l'identité est écarté.

Les recherches passent une à une (`taches.CLE_MATCHING`) : deux recherches
simultanées pourraient réserver le même B.
"""
from __future__ import annotations

import logging
import secrets
import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from bering.contexte import Contexte
from bering.core.temps import maintenant
from bering.db.models import (
    DIMENSIONS,
    MATCH_ACTIFS,
    Consent,
    ConsentKind,
    Match,
    MatchRequest,
    MatchStatus,
    Member,
    MemberProfile,
    MemberStatus,
    MemberType,
    RequestStatus,
)
from bering.llm.quarantaine import citer
from bering.llm.types import EmbedRequest, LLMMessage, LLMRequest, Role
from bering.prompts import classement
from bering.repertoire import Ligne
from bering.services import besoins, envoi, membres, profil, renvois, retours, taches
from bering.textes import t

logger = logging.getLogger(__name__)

MAX_RETENUS = 3
ALPHABET_CODE = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"   # sans 0/O, 1/I/L : lisible à voix haute


class ClassementIndisponible(Exception):
    """Le modèle n'a pas pu classer : la tâche sera rejouée (avec recul)."""


@dataclass(frozen=True)
class Candidat:
    membre: Member
    profil: MemberProfile
    retours: retours.Agregat | None = None


RANG_VERDICT = classement.RANG_VERDICT


@dataclass(frozen=True)
class Choix:
    candidat: Candidat
    verdict: str          # « exact », « proche » ou « angle » (prompts/classement)
    lien: str             # client, partenaire, expert, investisseur…
    manque: str           # sauf « exact » : ce qui le sépare de la demande
    raison_a: str
    raison_b: str
    apercu_a: str
    apercu_b: str


async def nouveau_code(session: AsyncSession) -> str:
    """Le code court d'une proposition (« K7M2 »), unique."""
    while True:
        code = "".join(secrets.choice(ALPHABET_CODE) for _ in range(4))
        if (await session.execute(select(Match.id).where(Match.code == code))).first() is None:
            return code


def langues_de(membre: Member) -> list[str]:
    return list(membre.languages or []) or [membres.langue(membre)]


def accord_de_partage():
    """La dernière décision du membre sur le partage anonymisé (sous-requête corrélée)."""
    return (select(Consent.granted)
            .where(Consent.member_id == Member.id, Consent.kind == ConsentKind.ANONYMIZED_SHARING)
            .order_by(Consent.recorded_at.desc()).limit(1)
            .correlate(Member).scalar_subquery())


def sollicites(cap_days: int):
    """
    Les membres SOLLICITÉS depuis moins de `cap_days` jours, toutes sources
    confondues (§ 4.7, § 9) : proposés en B, ou proposés en A sans l'avoir
    demandé (proposition proactive) — plus ceux qu'une proposition occupe.
    """
    limite = maintenant() - timedelta(days=cap_days)
    return (select(Match.member_b_id).where(
                or_(Match.status.in_(MATCH_ACTIFS), Match.proposed_b_at > limite))
            .union(select(Match.member_a_id).where(
                Match.request_id.is_(None), Match.proposed_a_at > limite)))


async def candidats(ctx: Contexte, session: AsyncSession, a: Member,
                    vecteur: list[float] | None, *, sur: str = "offers") -> list[Candidat]:
    """
    Les filtres stricts, puis l'ordre sémantique. Au plus `match_candidates`.
    `sur` : le vecteur de A comparé à ce que les candidats APPORTENT (`offers`,
    une demande) ou à ce qu'ils CHERCHENT (`needs` : des clients pour A).
    """
    s = ctx.settings
    limite = maintenant() - timedelta(days=s.cap_days)
    deja = (select(Match.member_b_id).where(Match.member_a_id == a.id)
            .union(select(Match.member_a_id).where(Match.member_b_id == a.id)))
    presentes = (select(Match.member_a_id).where(Match.introduced_at > limite)
                 .union(select(Match.member_b_id).where(Match.introduced_at > limite)))
    # Un expert est sollicité au plus `expert_cap_30_days` fois sur trente jours (§ 9).
    experts_satures = (select(Match.member_b_id)
                       .where(Match.proposed_b_at > maintenant() - timedelta(days=30))
                       .group_by(Match.member_b_id)
                       .having(func.count() >= s.expert_cap_30_days))
    requete = (
        select(Member, MemberProfile)
        .join(MemberProfile, MemberProfile.member_id == Member.id)
        .where(Member.id != a.id, Member.status == MemberStatus.ACTIVE,
               Member.is_admin.is_(False), Member.languages.overlap(langues_de(a)),
               Member.id.not_in(deja), Member.id.not_in(sollicites(s.cap_days)),
               Member.id.not_in(presentes), accord_de_partage().is_(True),
               ~and_(Member.member_type == MemberType.EXPERT, Member.id.in_(experts_satures)),
               # Les catégories en clair ; le reste (chiffré) se vérifie après lecture.
               MemberProfile.sector.is_not(None), MemberProfile.region.is_not(None)))
    if vecteur is not None:
        colonne = (MemberProfile.needs_embedding if sur == "needs"
                   else MemberProfile.offers_embedding)
        requete = requete.order_by(
            colonne.cosine_distance(vecteur).asc().nulls_last(),
            MemberProfile.updated_at.desc())
    else:
        requete = requete.order_by(MemberProfile.updated_at.desc())
    n = ctx.settings.match_candidates
    lignes = (await session.execute(requete.limit(n * 3))).all()
    retenus = [(m, p) for m, p in lignes if profil.minimal(p)][:n]
    agregats = await retours.agregats(session, [m.id for m, _p in retenus])
    return [Candidat(m, p, agregats.get(m.id)) for m, p in retenus]


async def _vecteur(ctx: Contexte, demande: MatchRequest) -> list[float] | None:
    """Le vecteur de la demande, calculé une fois et rangé. `None` sans fournisseur."""
    if demande.embedding is not None:
        return list(demande.embedding)
    rendu = await ctx.llm.embed(EmbedRequest([demande.body], purpose="vecteur_demande",
                                             member_id=demande.member_id,
                                             task="RETRIEVAL_QUERY", dimensions=DIMENSIONS))
    if not rendu.ok:
        if rendu.error_kind in profil.ECHECS_DURABLES:
            return None
        raise profil.VecteursIndisponibles(rendu.error_kind or "?")
    [vecteur] = rendu.vectors
    async with ctx.sessions() as session:
        ligne = await session.get(MatchRequest, demande.id)
        if ligne is not None:
            ligne.embedding = vecteur
            await session.commit()
    return vecteur


def _vec(valeur) -> list[float] | None:
    return list(valeur) if valeur is not None else None


async def dans_les_deux_sens(ctx: Contexte, session: AsyncSession, a: Member,
                             pa: MemberProfile) -> list[Candidat]:
    """
    Sans demande précise (proactif, exploration) : ceux qui apportent ce que A
    cherche, ET ceux qui cherchent ce que A apporte (ses clients potentiels),
    alternés, sans doublon. Au plus `match_candidates`.
    """
    besoins = await candidats(ctx, session, a, _vec(pa.needs_embedding))
    clients = await candidats(ctx, session, a, _vec(pa.offers_embedding), sur="needs")
    vus: set[uuid.UUID] = set()
    sortie: list[Candidat] = []
    alternes = [c for paire in zip(besoins, clients, strict=False) for c in paire]
    for c in alternes + besoins + clients:
        if c.membre.id not in vus:
            vus.add(c.membre.id)
            sortie.append(c)
    return sortie[:ctx.settings.match_candidates]


async def classer(ctx: Contexte, besoin: str, a: Member, pa: MemberProfile,
                  liste: list[Candidat], *, mode: str = "demande") -> tuple[list[Choix], bool]:
    """
    Le classement par le modèle, filtré par la garde d'anonymat. `besoin` : le
    texte de la demande, ou (proactif) les besoins du profil. `mode` : demande,
    proactif ou exploration (prompts/classement). Rend (choix, immédiat), les
    « exact » d'abord ; immédiat : la demande ne peut pas attendre.
    """
    etiquettes = {f"C{i}": c for i, c in enumerate(liste, start=1)}
    la = membres.langue(a)
    message = classement.message(
        citer(besoin, "besoin du membre A", 3000),
        citer(profil.fiche_anonyme(pa), "fiche anonyme du membre A", 3000), la,
        [(e, membres.langue(c.membre),
          citer(profil.fiche_anonyme(c.profil, retours.ligne(c.retours, "fr")),
                f"fiche anonyme du candidat {e}", 3000))
         for e, c in etiquettes.items()], mode=mode)
    r = await ctx.llm.complete(Role.WRITER, LLMRequest(
        system=classement.systeme(mode), messages=[LLMMessage("user", message)],
        purpose="classement", member_id=a.id, max_output_tokens=12000,
        json_schema=classement.SCHEMA, effort="medium"))
    if not r.ok or r.data is None:
        raise ClassementIndisponible(r.error_kind or "?")

    taire_a = profil.identifiants(a, pa)
    choix: list[Choix] = []
    for item in r.data.get("classement") or []:
        candidat = etiquettes.get(str(item.get("candidat", "")).strip().upper())
        if candidat is None or any(c.candidat is candidat for c in choix):
            continue
        verdict = str(item.get("verdict") or "")
        lien = str(item.get("lien") or "")
        if verdict not in RANG_VERDICT or lien not in classement.LIENS:
            continue
        if verdict == "angle" and mode != "demande":
            continue   # ce que A n'a pas demandé doit tomber juste
        manque = "" if verdict == "exact" else str(item.get("manque") or "").strip()[:200]
        textes = {k: str(item.get(k) or "").strip()[:600]
                  for k in ("raison_a", "raison_b", "apercu_a", "apercu_b")}
        if not all(textes.values()):
            continue
        taire_b = profil.identifiants(candidat.membre, candidat.profil)
        if (profil.fuite(textes["raison_a"] + "\n" + textes["apercu_b"], taire_b)
                or profil.fuite(textes["raison_b"] + "\n" + textes["apercu_a"], taire_a)):
            logger.warning("[matching] Candidat écarté : un texte aurait trahi une identité.")
            continue
        if manque and profil.fuite(manque, taire_b):
            manque = ""
        choix.append(Choix(candidat, verdict, lien, manque, **textes))
    # Les « exact » d'abord ; le tri est stable : l'ordre du modèle est gardé.
    choix.sort(key=lambda c: RANG_VERDICT[c.verdict], reverse=True)
    return choix[:MAX_RETENUS], r.data.get("immediat") is True


# Le texte de la proposition à A, selon le verdict.
TEXTE_PROPOSITION = {"exact": "proposition_a", "proche": "proposition_proche",
                     "angle": "proposition_angle"}


async def proposer_a(ctx: Contexte, session: AsyncSession, demande: MatchRequest | None,
                     a: Member, choix: Choix) -> Match:
    """
    La proposition anonyme à A (sans `demande` : proposition proactive), et son
    expiration. Un « proche » ou un « angle » est annoncé comme tel.
    """
    b, pb = choix.candidat.membre, choix.candidat.profil
    la = membres.langue(a)
    match = Match(id=uuid.uuid4(), code=await nouveau_code(session),
                  request_id=demande.id if demande else None,
                  member_a_id=a.id, member_b_id=b.id, status=MatchStatus.PROPOSED_A,
                  score=RANG_VERDICT[choix.verdict], reason_a=choix.raison_a, reason_b=choix.raison_b,
                  preview_a=choix.apercu_a, preview_b=choix.apercu_b,
                  proposed_a_at=maintenant())
    session.add(match)
    if demande is not None:
        demande.status = RequestStatus.MATCHING
    carte = profil.carte_proposition(pb, choix.apercu_b, la,
                                     retours.ligne(choix.candidat.retours, la))
    envoi.deposer(session, a.id,
                  t("proposition_proactive" if demande is None else
                    TEXTE_PROPOSITION[choix.verdict], la, carte=carte,
                    raison=choix.raison_a, code=match.code),
                  [(f"a:oui:{match.code}", t("bouton_a_oui", la)),
                   (f"a:non:{match.code}", t("bouton_a_non", la))],
                  extra={"match": match.code, "pour": "a"})
    await taches.plus_tard(session, taches.EXPIRER_A, match.id,
                           timedelta(days=ctx.settings.answer_a_days))
    return match


async def ouvrir(ctx: Contexte, session: AsyncSession, demande: MatchRequest) -> None:
    """La demande est assez précise : elle s'ouvre, et sa recherche part."""
    demande.status = RequestStatus.OPEN
    ttl = timedelta(days=ctx.settings.request_ttl_days)
    demande.expires_at = maintenant() + ttl
    await session.flush()
    await taches.chercher(session, demande.id, premiere=True)
    await taches.expirer_demande(session, demande.id, ttl)


async def _proposition_sans_suite(session: AsyncSession, demande_id: uuid.UUID) -> bool:
    """
    Une proposition faite pour cette demande n'a pas abouti : refusée (par A, par
    B, par l'équipe), ou laissée sans réponse par B. Un silence de A n'en est pas
    une : on ne le relance pas.
    """
    return (await session.execute(select(Match.id).where(
        Match.request_id == demande_id,
        or_(Match.status.in_([MatchStatus.DECLINED_A, MatchStatus.DECLINED_B,
                              MatchStatus.REJECTED_ADMIN]),
            and_(Match.status == MatchStatus.EXPIRED, Match.proposed_b_at.is_not(None))))
        .limit(1))).first() is not None


def _deposer_renvoi(session: AsyncSession, a: Member, cle: str, lignes: list[Ligne]) -> None:
    la = membres.langue(a)
    envoi.deposer(session, a.id, t(cle, la, lignes=renvois.lignes_de_texte(lignes, la)))


async def chercher(ctx: Contexte, payload: dict[str, Any]) -> None:
    """Gestionnaire de la tâche `chercher`."""
    demande_id = uuid.UUID(payload["request_id"])
    premiere = bool(payload.get("premiere"))
    async with ctx.sessions() as session:
        demande = await session.get(MatchRequest, demande_id)
        if demande is None or demande.status != RequestStatus.OPEN:
            return
        a = await session.get(Member, demande.member_id)
        if a is None or a.status != MemberStatus.ACTIVE:
            return
        pa = await profil.obtenir(session, a.id)
        sans_suite = await _proposition_sans_suite(session, demande_id)
        await session.commit()

    vecteur = await _vecteur(ctx, demande)
    async with ctx.sessions() as session:
        liste = await candidats(ctx, session, a, vecteur)
    choix, immediat = await classer(ctx, demande.body, a, pa, liste) if liste else ([], False)
    retenu = next((c for c in choix if c.verdict == "exact"), None)
    # Le plus proche (le bon type, une précision manque), sinon l'autre angle, seulement à
    # la première recherche : ensuite, on attend le bon profil (un nouveau membre relance, § 6.3).
    if retenu is None and premiere and choix:
        retenu = choix[0]
    # Les sources externes, une fois par demande. `None` : pas consultées, ou modèle en panne.
    lignes: list[Ligne] | None = None
    if demande.referred_at is None and (
            (premiere and immediat) or (retenu is None and (premiere or sans_suite))):
        lignes = await renvois.choisir(ctx, demande.body, a, pa)
    logger.info("[matching] Demande %s : %d candidat(s), %s, %d source(s) externe(s).", demande_id,
                len(liste), retenu.verdict if retenu else "pas de bon match", len(lignes or []))

    async with ctx.sessions() as session:
        demande = await session.get(MatchRequest, demande_id, with_for_update=True)
        if demande is None or demande.status != RequestStatus.OPEN:
            return   # annulée ou expirée pendant la recherche
        if lignes is not None:
            demande.referred_at = maintenant()
            demande.referrals = [x.source for x in lignes]
        # Le profil demandé manque, même si un « proche » ou un autre angle est proposé.
        if retenu is not None and retenu.verdict == "exact":
            besoins.lever(demande)
        elif premiere or sans_suite:
            await besoins.noter(session, demande)
        if retenu is not None:
            if lignes:       # avant la proposition : ses boutons restent le dernier message
                _deposer_renvoi(session, a, "renvoi_immediat", lignes)
            await proposer_a(ctx, session, demande, a, retenu)
        elif premiere:
            la = membres.langue(a)
            envoi.deposer(session, a.id, t("pas_de_match", la, renvoi=t(
                "renvoi", la, lignes=renvois.lignes_de_texte(lignes, la)) if lignes else ""))
        elif lignes:
            _deposer_renvoi(session, a, "renvoi_seul", lignes)
        else:
            await session.commit()
            return
        await session.commit()
    await envoi.expedier(ctx, a.id)


MAX_PISTES = 3


async def explorer(ctx: Contexte, payload: dict[str, Any]) -> None:
    """
    Gestionnaire de `explorer` : une demande VAGUE (« développer mon
    entreprise »). On ne propose personne : on montre à A, en une ligne
    chacune, les pistes que le cercle lui offre (un client, un programme, un
    expert…), et il choisit celle à creuser. Rien n'est réservé ni sollicité :
    aucune carte n'est grillée. Sa réponse précise la demande (tour ordinaire).
    """
    demande_id = uuid.UUID(payload["request_id"])
    async with ctx.sessions() as session:
        demande = await session.get(MatchRequest, demande_id)
        if demande is None or demande.status != RequestStatus.DRAFT:
            return
        a = await session.get(Member, demande.member_id)
        if a is None or a.status != MemberStatus.ACTIVE:
            return
        pa = await profil.obtenir(session, a.id)
        liste = await dans_les_deux_sens(ctx, session, a, pa)
        await session.commit()
    choix, _ = (await classer(ctx, demande.body, a, pa, liste, mode="exploration")
                if liste else ([], False))
    la = membres.langue(a)
    lignes = [f"• {t('lien_' + c.lien, la)} : {c.apercu_b}" for c in choix[:MAX_PISTES]]
    logger.info("[matching] Demande vague %s : %d piste(s).", demande_id, len(lignes))
    async with ctx.sessions() as session:
        demande = await session.get(MatchRequest, demande_id, with_for_update=True)
        if demande is None or demande.status != RequestStatus.DRAFT:
            return   # précisée, ou annulée, pendant l'exploration
        envoi.deposer(session, a.id, t("pistes", la, lignes="\n".join(lignes)) if lignes
                      else t("pistes_aucune", la))
        await session.commit()
    await envoi.expedier(ctx, a.id)


async def revoir_demandes(ctx: Contexte, membre_id: uuid.UUID, limite: int = 20) -> int:
    """
    Un profil vient d'être complété ou mis à jour : les demandes OUVERTES des
    autres sont recherchées de nouveau (§ 6.3). Rend le nombre relancé.
    """
    async with ctx.sessions() as session:
        ids = list((await session.execute(
            select(MatchRequest.id).where(MatchRequest.status == RequestStatus.OPEN,
                                          MatchRequest.member_id != membre_id)
            .order_by(MatchRequest.created_at.desc()).limit(limite))).scalars())
        for demande_id in ids:
            await taches.chercher(session, demande_id)
        await session.commit()
    return len(ids)


async def plonger(ctx: Contexte, payload: dict[str, Any]) -> None:
    """Gestionnaire de `plonger` : vecteurs du profil, puis les demandes ouvertes revues."""
    membre_id = uuid.UUID(payload["member_id"])
    await profil.plonger(ctx, membre_id)
    async with ctx.sessions() as session:
        membre = await session.get(Member, membre_id)
        pm = await profil.obtenir(session, membre_id)
        await session.commit()
    if membre is not None and membre.status == MemberStatus.ACTIVE and profil.minimal(pm):
        await revoir_demandes(ctx, membre_id)
