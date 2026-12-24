"""
L'orchestrateur d'un tour (phases 1 et 2) : un membre a écrit, que faire ?

Trois temps, et aucun appel au modèle pendant une transaction :

1. **L'accord et les boutons** — sans modèle. Tant que le membre n'a pas donné
   son accord (profil, partage anonymisé, retours agrégés, contact WhatsApp),
   on ne fait que le lui demander : rien n'est analysé ni retenu. Les boutons
   (« Oui, présentez-nous », « C'est juste ») sont des décisions exactes : on les
   applique tels quels.
2. **L'analyse, puis les actions** — le modèle rapide (Gemini) classe le tour et
   extrait les faits (`prompts/analyse`) ; le CODE décide : écrire le profil
   sans écraser ce que le membre a dit, ouvrir ou préciser une demande (deux
   questions au plus), répondre à une proposition, noter une raison de refus,
   mettre en pause, signaler un expert probable à l'équipe.
3. **La réponse** — Claude rédige sur la « situation » établie par le code
   (`prompts/reponse`) ; elle passe la garde d'anonymat avant de partir. Les
   textes qui engagent (accord, propositions, résumé du profil, présentations)
   sont fixes (`textes.py`) et partent à part.

Chaque temps valide ses décisions ET marque ses messages traités dans la même
transaction : un tour rejoué (panne, redémarrage) ne refait jamais une action.
Ce qui part est déposé dans la boîte d'envoi ; le tour la vide ensuite.
"""
from __future__ import annotations

import dataclasses
import logging
import re
import uuid
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from bering.contexte import Contexte
from bering.core.temps import maintenant
from bering.db.models import (
    Call,
    CallStatus,
    ConsentKind,
    Direction,
    Match,
    MatchRequest,
    MatchStatus,
    Member,
    MemberProfile,
    MemberStatus,
    MemberType,
    Message,
    MessageStatus,
    ProfileSource,
    RequestStatus,
)
from bering.llm.quarantaine import citer
from bering.llm.types import LLMMessage, LLMRequest, Role
from bering.prompts import NOM_LANGUE, analyse, reponse
from bering.services import (
    admin,
    appels,
    envoi,
    matching,
    membres,
    memoire,
    mises_en_relation,
    profil,
    questions,
    retours,
    suggestion,
    taches,
)
from bering.textes import t
from bering.whatsapp.evenements import LISIBLES

logger = logging.getLogger(__name__)

VERSION_ACCORD = "whatsapp-2026-12-v1"
ACCORDS = (ConsentKind.WHATSAPP_CONTACT, ConsentKind.PROFILE_AND_CALLS,
           ConsentKind.ANONYMIZED_SHARING, ConsentKind.AGGREGATED_FEEDBACK)
# Un « oui » écrit plutôt que cliqué, après la demande d'accord.
OUI_ACCORD = {"oui", "ok", "okay", "oké", "d'accord", "daccord", "j'accepte", "accepte",
              "ja", "akkoord", "ik ga akkoord", "yes", "i agree", "agree", "👍"}
MAX_DEMANDES = 3            # demandes en cours (brouillon, ouverte, en cours) par membre
MAX_PRECISIONS = 2          # questions de précision sur une demande (§ 4.4.2)
# Les intentions qu'un texte fixe suffit à servir.
SANS_REDACTION = {"reponse_proposition", "raison_refus", "confirmation_profil", "voir_profil",
                  "salutation", "autre"}
QUESTION_DECRITE = {
    "role": "ce qu'il fait, ou ce qu'il a fait jusqu'ici (question OUVERTE : il dirige peut-être "
            "une entreprise, travaille pour une autre, ou ne travaille plus ; ne suppose rien)",
    "sector": "le ou les secteurs qu'il connaît le mieux",
    "region": "où il est basé (Bruxelles, Wallonie, Flandre)",
    "projects": "ce qui l'occupe le plus en ce moment",
    "needs": "qui il aimerait rencontrer en ce moment",
    "offers": "ce qu'il pourrait apporter aux autres membres",
}
# À qui ne travaille plus, certaines questions se posent autrement.
QUESTION_SELON = {"experience": {
    "projects": "ce qu'il aurait envie de faire de son temps aujourd'hui",
    "offers": "ce qu'il aimerait partager de son expérience",
    "needs": "les personnes qu'il aurait plaisir ou intérêt à rencontrer (sans supposer qu'il lui "
             "manque quelque chose)",
}}
CHAMPS_LUS = {"situation": "situation", "details": "des détails sur son parcours et ce qu'il fait",
              "first_name": "prénom", "last_name": "nom", "role": "rôle", "company": "entreprise",
              "sector": "secteur", "company_size": "taille", "region": "région", "stage": "stade",
              "projects": "projets", "needs": "besoins", "offers": "ce qu'il apporte",
              "languages": "langues"}


@dataclass
class Situation:
    """Ce que le code sait au moment d'écrire au modèle."""
    texte: str
    a_taire: list[str] = field(default_factory=list)
    en_attente: list[Match] = field(default_factory=list)      # propositions sans réponse du membre
    refus_a_expliquer: list[Match] = field(default_factory=list)
    brouillon_id: uuid.UUID | None = None
    en_cours: int = 0                                           # demandes en cours


@dataclass
class Plan:
    """Ce que le tour a décidé de dire."""
    notes: list[str] = field(default_factory=list)
    question: str | None = None        # la question à poser (dans la langue du membre)
    consigne_question: str | None = None
    repli: str | None = None           # le texte si le modèle ne rédige pas
    apres: list[tuple[str, list[tuple[str, str]] | None]] = field(default_factory=list)
    fixe: bool = False                 # un texte fixe a déjà répondu
    exclusif: bool = False             # un texte fixe suffit, pas de rédaction
    intentions: set[str] = field(default_factory=set)
    approfondir: str = ""              # ce qui mérite d'être creusé (dit par l'analyse)


# ── Le tour ───────────────────────────────────────────────────────────────────

async def traiter(ctx: Contexte, membre: Member, messages: list[Message],
                  langue: str) -> set[uuid.UUID]:
    """
    Décide et dépose les réponses ; marque les messages traités. Rend les
    membres dont la boîte a reçu quelque chose (le membre lui-même compris).
    Ne lève qu'AVANT d'avoir validé une décision (le tour peut alors être rejoué).
    """
    if membre.is_admin:
        return await admin.traiter(ctx, membre, messages)
    if membre.status == MemberStatus.DELETED:
        await _clore(ctx, messages, MessageStatus.IGNORED)
        return set()

    boutons = [m for m in messages if (m.payload or {}).get("choix_id")]
    textes = [m for m in messages if m not in boutons]
    boites: set[uuid.UUID] = {membre.id}

    # 1. L'accord et les boutons.
    async with ctx.sessions() as session:
        m = await session.get(Member, membre.id, with_for_update=True)
        assert m is not None
        accorde = await membres.consentement_actuel(session, m.id, ConsentKind.PROFILE_AND_CALLS)
        vient_d_accepter = refuse = False
        for message in boutons:
            choix = message.payload["choix_id"]
            if choix == "accord:oui" and not accorde:
                await _accorder(session, m, langue)
                accorde = vient_d_accepter = True
            elif choix == "accord:non" and not accorde:
                await membres.consentir(session, m.id, ConsentKind.PROFILE_AND_CALLS,
                                        accorde=False, version=VERSION_ACCORD, source="whatsapp")
                refuse = True
        if not accorde and _dit_oui(textes) and await _deja_ecrit(session, m.id):
            await _accorder(session, m, langue)
            accorde = vient_d_accepter = True
            textes = []
        inscrit_site = accorde and m.status == MemberStatus.PROSPECT
        if inscrit_site:
            # Accords donnés sur le site (§ 7.3) : il est accueilli, sans seconde demande.
            _activer(m, langue)
            vient_d_accepter = True
        if not accorde:
            if refuse:
                envoi.deposer(session, m.id, t("accord_refuse", langue))
            else:
                await _demander_accord(ctx, session, m, langue)
            await _marquer(session, messages, MessageStatus.DONE)
            await session.commit()
            return boites
        for message in boutons:
            boites |= await _bouton(ctx, session, m, message.payload["choix_id"], langue)
        await _marquer(session, boutons, MessageStatus.DONE)
        # Un simple « oui », juste après une suggestion : le même geste que son bouton.
        if not vient_d_accepter and _dit_oui(textes):
            suggeree = await suggestion.en_suspens(session, m.id)
            if suggeree:
                await suggestion.repondre(ctx, session, m, suggeree, True)
                await _marquer(session, textes, MessageStatus.DONE)
                textes = []
        await session.commit()

    lisibles = [m for m in textes if m.kind in LISIBLES and m.body]
    if textes and not lisibles:
        async with ctx.sessions() as session:
            envoi.deposer(session, membre.id, t("non_lisible", langue))
            await _marquer(session, textes, MessageStatus.DONE)
            await session.commit()
        return boites
    if not lisibles and not vient_d_accepter:
        return boites

    # 2. L'analyse, puis les actions.
    fil = await historique(ctx, membre.id)
    async with ctx.sessions() as session:
        situation = await _situation(session, membre.id, langue, vient_d_accepter)
        await session.commit()
    donnees = await _analyser(ctx, membre.id, situation, fil) if fil else None

    plan = Plan()
    async with ctx.sessions() as session:
        m = await session.get(Member, membre.id, with_for_update=True)
        assert m is not None
        p = await profil.obtenir(session, m.id)
        if donnees is None:
            _sans_analyse(plan, p, langue, vient_d_accepter)
        else:
            boites |= await _agir(ctx, session, m, p, donnees, situation, langue, plan)
        if inscrit_site:
            plan.notes.insert(0, "Il s'est inscrit sur le site de BeRing et vient de répondre au "
                                 "message d'accueil, qui lui a expliqué ce qu'est BeRing : son "
                                 "accès est ACTIVÉ. Dis-le-lui chaleureusement en une phrase, sans "
                                 "réexpliquer BeRing ; s'il a écrit quelque chose, reprends-le.")
        elif vient_d_accepter:
            plan.notes.insert(0, "Il vient d'accepter les conditions de BeRing : remercie-le en "
                                 "quelques mots ; s'il avait écrit quelque chose avant, reprends-le.")
            plan.repli = plan.repli or t("bienvenue", langue)
        if not plan.exclusif:
            # Au premier contact, l'appel d'accueil d'abord ; les questions en texte
            # viennent au tour suivant, s'il préfère écrire.
            invite = (vient_d_accepter and "appel" not in plan.intentions
                      and await _inviter_accueil(ctx, session, m, langue, plan))
            if not invite:
                _accueil(plan, p, m, langue)
        await _marquer(session, textes, MessageStatus.DONE)
        await memoire.planifier(session, m.id)
        await session.commit()

    if plan.exclusif or (plan.fixe and plan.intentions <= SANS_REDACTION and not plan.question):
        await _deposer_apres(ctx, membre.id, plan)
        return boites

    # 3. La réponse.
    texte = await _rediger(ctx, membre.id, fil, langue, plan)
    dernier = (lisibles or textes or messages)[-1]
    async with ctx.sessions() as session:
        envoi.deposer(session, membre.id, texte,
                      en_reponse_a=dernier.wa_message_id if len(lisibles) > 1 else None)
        await session.commit()
    await _deposer_apres(ctx, membre.id, plan)
    return boites


async def _marquer(session: AsyncSession, messages: list[Message], statut: MessageStatus) -> None:
    if messages:
        await session.execute(update(Message).where(Message.id.in_([m.id for m in messages]))
                              .values(status=statut))


async def _clore(ctx: Contexte, messages: list[Message], statut: MessageStatus) -> None:
    async with ctx.sessions() as session:
        await _marquer(session, messages, statut)
        await session.commit()


async def _deposer_apres(ctx: Contexte, membre_id: uuid.UUID, plan: Plan) -> None:
    if not plan.apres:
        return
    async with ctx.sessions() as session:
        for texte, boutons in plan.apres:
            envoi.deposer(session, membre_id, texte, boutons)
        await session.commit()


# ── L'accord ──────────────────────────────────────────────────────────────────

def _normaliser(texte: str) -> str:
    return re.sub(r"[\s.!,;:]+$", "", texte.strip().lower().replace("’", "'"))


def _dit_oui(messages: list[Message]) -> bool:
    return bool(messages) and all(_normaliser(m.body or "") in OUI_ACCORD for m in messages)


async def _deja_ecrit(session: AsyncSession, membre_id: uuid.UUID) -> bool:
    """Avant l'accord, BeRing n'écrit que pour le demander : un message sortant = demandé."""
    return (await session.execute(
        select(Message.id).where(Message.member_id == membre_id,
                                 Message.direction == Direction.OUT).limit(1))
    ).scalar_one_or_none() is not None


async def _demander_accord(ctx: Contexte, session: AsyncSession, m: Member, langue: str) -> None:
    boutons = [("accord:oui", t("bouton_accord_oui", langue)),
               ("accord:non", t("bouton_accord_non", langue))]
    if await _deja_ecrit(session, m.id):
        envoi.deposer(session, m.id, t("accord_rappel", langue), boutons)
        return
    prenom = m.first_name or m.wa_profile_name
    url = ctx.settings.privacy_url.strip()
    envoi.deposer(session, m.id, t("accord", langue, nom=f" {prenom}" if prenom else "",
                                   lien=t("lien_confidentialite", langue, url=url) if url else ""),
                  boutons)


async def _accorder(session: AsyncSession, m: Member, langue: str) -> None:
    for genre in ACCORDS:
        await membres.consentir(session, m.id, genre, accorde=True, version=VERSION_ACCORD,
                                source="whatsapp")
    _activer(m, langue)


def _activer(m: Member, langue: str) -> None:
    """Le prospect devient membre actif (demandeur, sauf si l'équipe en a décidé autrement)."""
    if m.status == MemberStatus.PROSPECT:
        m.status = MemberStatus.ACTIVE
    if m.member_type is None:
        m.member_type = MemberType.SEEKER
    m.preferred_language = m.preferred_language or langue
    m.languages = sorted(set(m.languages or []) | {langue})


# ── Les boutons ───────────────────────────────────────────────────────────────

async def _profil_confirme(session: AsyncSession, m: Member, langue: str) -> str:
    """
    La fin de l'accueil : BeRing viendra de lui-même, et demande s'il cherche déjà
    quelqu'un. Pas si une demande est en cours, ni après un appel (la voix l'a demandé).
    """
    demande = (await session.execute(select(MatchRequest.id).where(
        MatchRequest.member_id == m.id, MatchRequest.status.in_(
            [RequestStatus.DRAFT, RequestStatus.OPEN, RequestStatus.MATCHING])).limit(1))
    ).scalar_one_or_none()
    appel = (await session.execute(select(Call.id).where(
        Call.member_id == m.id, Call.status == CallStatus.DONE).limit(1))).scalar_one_or_none()
    texte = t("profil_confirme", langue)
    if demande is None and appel is None:
        texte += "\n\n" + t("profil_recherche", langue)
    return texte


async def _bouton(ctx: Contexte, session: AsyncSession, m: Member, choix: str,
                  langue: str) -> set[uuid.UUID]:
    genre, _, reste = choix.partition(":")
    if choix == "profil:ok":
        p = await profil.obtenir(session, m.id)
        p.confirmed_at = maintenant()
        envoi.deposer(session, m.id, await _profil_confirme(session, m, langue))
        return {m.id}
    if genre == "s":
        decision, _, reference = reste.partition(":")
        await suggestion.repondre(ctx, session, m, reference, decision == "oui")
        return {m.id}
    if genre not in ("a", "b"):
        return set()   # un bouton d'un autre usage (ou périmé) : rien à faire
    decision, _, code = reste.partition(":")
    match = await mises_en_relation.par_code(session, code)
    proprietaire = (match.member_a_id if genre == "a" else match.member_b_id) if match else None
    if match is None or proprietaire != m.id:
        envoi.deposer(session, m.id, t("deja_traite", langue, code=code))
        return {m.id}
    if genre == "a":
        return await mises_en_relation.repondre_a(ctx, session, match, decision == "oui")
    return await mises_en_relation.repondre_b(ctx, session, match, decision == "oui")


# ── La situation ──────────────────────────────────────────────────────────────

async def situation(session: AsyncSession, membre_id: uuid.UUID, langue: str) -> Situation:
    """Ce que BeRing sait du membre, pour une rédaction hors d'un tour (point de la semaine)."""
    return await _situation(session, membre_id, langue)


async def _situation(session: AsyncSession, membre_id: uuid.UUID, langue: str,
                     vient_d_accepter: bool = False) -> Situation:
    m = await session.get(Member, membre_id)
    assert m is not None
    p = await profil.obtenir(session, membre_id)
    s = Situation(texte="")
    prenom = m.first_name or m.wa_profile_name or "inconnu"
    lignes = [f"Le membre : prénom {prenom} ; type {m.member_type.value if m.member_type else '—'} ;"
              f" statut {m.status.value} ; il écrit en {NOM_LANGUE.get(langue, langue)}."]
    resume = profil.resume(p, m, "fr")
    lignes.append("Son profil (ce que BeRing a retenu) :\n" + (resume or "(vide : l'accueil "
                                                                         "commence)"))
    if p.memory:
        lignes.append("Ce qu'il a raconté dans vos échanges plus anciens (mémoire résumée par "
                      "BeRing) :\n" + citer(p.memory, "mémoire résumée des échanges", 4000))
    dernier_appel = await appels.dernier_resume(session, membre_id)
    if dernier_appel:
        lignes.append(f"Compte rendu de votre dernier appel vocal ({dernier_appel[0]}) :\n"
                      + citer(dernier_appel[1], "compte rendu d'un appel", 3000))
    if p.checkin_at and maintenant() - p.checkin_at < timedelta(days=3):
        lignes.append("Tu lui as demandé de ses nouvelles récemment (le point de la semaine), en "
                      "proposant un appel s'il préfère. S'il en donne : rebondis sur ce qu'il dit, "
                      "sans lui proposer toi-même de chercher quelqu'un (une suggestion part à "
                      "part, plus tard, si le cercle peut l'aider). S'il demande quelqu'un, c'est "
                      "une demande.")
    suggeree = await suggestion.recente(session, membre_id)
    if suggeree:
        lignes.append(f"Tu lui as suggéré de lancer cette recherche : « {suggeree} ». S'il "
                      "l'accepte, la précise ou la modifie, c'est une demande, assez précise.")
    if p.confirmed_at:
        lignes.append("Il a confirmé ce résumé.")
    elif p.summary_sent_at:
        lignes.append("Le résumé de son profil lui a été montré ; il ne l'a pas encore confirmé.")

    demandes = list((await session.execute(
        select(MatchRequest).where(MatchRequest.member_id == membre_id,
                                   MatchRequest.status.in_([RequestStatus.DRAFT, RequestStatus.OPEN,
                                                            RequestStatus.MATCHING]))
        .order_by(MatchRequest.created_at))).scalars())
    s.en_cours = len(demandes)
    for d in demandes:
        if d.status == RequestStatus.DRAFT:
            s.brouillon_id = d.id
            lignes.append(f"Demande en cours de précision ({d.clarifications} question(s) déjà "
                          f"posée(s) sur {MAX_PRECISIONS}) : « {d.body} »")
        else:
            etat = "une proposition est en cours" if d.status == RequestStatus.MATCHING else \
                "recherche en cours, personne de convaincant pour l'instant"
            lignes.append(f"Demande ouverte ({etat}) : « {d.body} »")

    recents = maintenant() - timedelta(hours=24)
    matchs = (await session.execute(
        select(Match).where(or_(Match.member_a_id == membre_id, Match.member_b_id == membre_id),
                            Match.status.in_([MatchStatus.PROPOSED_A, MatchStatus.AWAITING_ADMIN,
                                              MatchStatus.PROPOSED_B, MatchStatus.DECLINED_A,
                                              MatchStatus.DECLINED_B]))
        .order_by(Match.created_at.desc()).limit(10))).scalars().all()
    for x in matchs:
        est_a = x.member_a_id == membre_id
        autre = await session.get(Member, x.member_b_id if est_a else x.member_a_id)
        pa = await profil.obtenir(session, autre.id)
        if x.status in (MatchStatus.PROPOSED_A, MatchStatus.AWAITING_ADMIN,
                        MatchStatus.PROPOSED_B) and (est_a or x.status == MatchStatus.PROPOSED_B):
            s.a_taire += profil.identifiants(autre, pa)
        if est_a and x.status == MatchStatus.PROPOSED_A:
            s.en_attente.append(x)
            carte = profil.carte_proposition(
                pa, x.preview_b, langue, retours.ligne(await retours.agregat(session, autre.id),
                                                       langue))
            lignes.append(f"Proposition réf. {x.code}, qui attend SA réponse (oui ou non) — "
                          f"fiche anonyme de la personne proposée :\n"
                          + citer(f"{carte}\nPourquoi : {x.reason_a}\n\nCe que tu sais "
                                  f"d'elle, pour répondre à ses questions :\n"
                                  f"{profil.fiche_anonyme(pa)}", "fiche anonyme d'un membre"))
        elif est_a and x.status == MatchStatus.AWAITING_ADMIN:
            lignes.append(f"Proposition réf. {x.code} : il a accepté ; l'équipe la vérifie avant "
                          "de contacter l'autre personne.")
        elif est_a and x.status == MatchStatus.PROPOSED_B:
            lignes.append(f"Proposition réf. {x.code} : il a accepté ; l'autre personne a été "
                          "contactée, on attend sa réponse.")
        elif not est_a and x.status == MatchStatus.PROPOSED_B:
            s.en_attente.append(x)
            carte = profil.carte_proposition(
                pa, x.preview_a, langue, retours.ligne(await retours.agregat(session, autre.id),
                                                       langue))
            lignes.append(f"On lui propose d'aider quelqu'un, réf. {x.code} ; cela attend SA "
                          f"réponse (oui ou non) — fiche anonyme de la personne :\n"
                          + citer(f"{carte}\nPourquoi lui : {x.reason_b}\n\nCe que tu sais "
                                  f"d'elle, pour répondre à ses questions :\n"
                                  f"{profil.fiche_anonyme(pa)}", "fiche anonyme d'un membre"))
        elif (est_a and x.status == MatchStatus.DECLINED_A and not x.refusal_reason
              and x.answered_a_at and x.answered_a_at > recents):
            s.refus_a_expliquer.append(x)
            lignes.append(f"Il vient de refuser la proposition réf. {x.code} ; on lui a demandé "
                          "ce qui ne convenait pas.")
        elif (not est_a and x.status == MatchStatus.DECLINED_B and not x.refusal_reason
              and not x.refusal_relayed_at):
            s.refus_a_expliquer.append(x)
            lignes.append(f"Il vient de décliner la demande d'aide réf. {x.code} ; on lui a "
                          "demandé pourquoi (facultatif).")
    if vient_d_accepter:
        lignes.append("Il vient de donner son accord : analyse TOUT ce qu'il a écrit dans la "
                      "conversation (y compris avant son accord), pas seulement son dernier "
                      "message.")
    s.texte = "\n\n".join(lignes)
    return s


async def historique(ctx: Contexte, membre_id: uuid.UUID) -> list[LLMMessage]:
    """Les derniers échanges VUS par le membre, dans l'ordre, au format d'une conversation."""
    async with ctx.sessions() as session:
        lignes = list((await session.execute(
            select(Message.direction, Message.body)
            .where(Message.member_id == membre_id, Message.body.is_not(None), memoire.vus())
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(memoire.HISTORIQUE))).all())
    fil: list[LLMMessage] = []
    for direction, corps in reversed(lignes):
        role = "user" if direction == Direction.IN else "assistant"
        if fil and fil[-1].role == role:
            fil[-1] = LLMMessage(role, f"{fil[-1].content}\n{corps}")
        else:
            fil.append(LLMMessage(role, corps))
    while fil and fil[0].role != "user":
        fil.pop(0)
    while fil and fil[-1].role != "user":
        fil.pop()
    return fil


# ── L'analyse et les actions ──────────────────────────────────────────────────

async def _analyser(ctx: Contexte, membre_id: uuid.UUID, situation: Situation,
                    fil: list[LLMMessage]) -> dict[str, Any] | None:
    r = await ctx.llm.complete(Role.FAST, LLMRequest(
        system=analyse.systeme(situation.texte), messages=fil, purpose="analyse_tour",
        member_id=membre_id, max_output_tokens=8000, json_schema=analyse.SCHEMA))
    return r.data if r.ok else None


def _sans_analyse(plan: Plan, p: MemberProfile, langue: str, vient_d_accepter: bool) -> None:
    """Le modèle d'analyse n'est pas là : un texte fixe, rien de retenu."""
    plan.repli = t("bienvenue", langue) if vient_d_accepter else t("indisponible", langue)
    plan.exclusif = True
    plan.apres.append((plan.repli, None))


def _cible(candidats: list[Match], code: str) -> Match | None:
    code = code.strip().upper()
    for m in candidats:
        if m.code == code:
            return m
    return candidats[0] if len(candidats) == 1 and not code else None


async def _agir(ctx: Contexte, session: AsyncSession, m: Member, p: MemberProfile,
                donnees: dict[str, Any], situation: Situation, langue: str,
                plan: Plan) -> set[uuid.UUID]:
    boites: set[uuid.UUID] = set()
    donne_des_nouvelles = p.checkin_at and maintenant() - p.checkin_at < suggestion.FRAICHES
    intentions = [i for i in donnees.get("intentions") or [] if i in analyse.INTENTIONS]
    plan.intentions = set(intentions)
    plan.approfondir = str(donnees.get("approfondir") or "").strip()[:300]

    # Les faits. Une CORRECTION est la parole du membre ; le reste, une déduction.
    source = ProfileSource.MEMBER if "correction_profil" in intentions else ProfileSource.AI
    changes = profil.appliquer(p, m, donnees.get("faits") or {}, source)
    if changes:
        plan.notes.append("Tu viens de retenir de lui : "
                          + ", ".join(CHAMPS_LUS.get(c, c) for c in changes) + ".")
        if set(changes) & profil.CHAMPS_MATCHING:
            await taches.plonger(session, m.id)
    if donne_des_nouvelles and (changes or "info_profil" in intentions):
        await taches.suggerer(session, m.id)
    if "confirmation_profil" in intentions and p.summary_sent_at and not p.confirmed_at:
        p.confirmed_at = maintenant()
        plan.apres.append((await _profil_confirme(session, m, langue), None))
        plan.fixe = True
    if "voir_profil" in intentions:
        plan.apres.append((t("resume_profil", langue, lignes=profil.resume(p, m, langue)),
                           [("profil:ok", t("bouton_profil_ok", langue))]))
        p.summary_sent_at = p.summary_sent_at or maintenant()
        plan.fixe = True

    # Ce qui se dit en un texte fixe, et rien d'autre.
    if "suppression" in intentions:
        email = ctx.settings.contact_email.strip()
        plan.apres.append((t("suppression", langue, email=email) if email
                           else t("suppression_equipe", langue), None))
        boites |= await admin.alerter(ctx, session, f"Demande de suppression des données : "
                                                    f"{membres.nom_complet(m)} (+{m.phone}). "
                                                    f"Quand elle arrive par email : "
                                                    f"« effacer +{m.phone} ».")
        plan.exclusif = True
        return boites
    if "pause" in intentions:
        if m.status == MemberStatus.ACTIVE:
            m.status = MemberStatus.PAUSED
        plan.apres.append((t("pause", langue), None))
        plan.exclusif = True
        return boites
    if "reprise" in intentions and m.status == MemberStatus.PAUSED:
        m.status = MemberStatus.ACTIVE
        await admin.relancer_ouvertes(session, m.id)
        plan.apres.append((t("reprise", langue), None))
        plan.exclusif = True
        return boites

    # Une réponse écrite à une proposition (sans bouton).
    proposition = donnees.get("proposition") or {}
    if proposition.get("decision") in ("oui", "non"):
        cible = _cible(situation.en_attente, str(proposition.get("code") or ""))
        if cible is not None:
            match = await mises_en_relation.par_id(session, cible.id)
            oui = proposition["decision"] == "oui"
            if match is not None and match.member_a_id == m.id:
                boites |= await mises_en_relation.repondre_a(ctx, session, match, oui)
            elif match is not None:
                boites |= await mises_en_relation.repondre_b(ctx, session, match, oui)
            plan.fixe = True

    # La raison d'un refus.
    raison = str(donnees.get("raison_refus") or "").strip()
    if raison and situation.refus_a_expliquer:
        match = await mises_en_relation.par_id(session, situation.refus_a_expliquer[0].id)
        if match is not None:
            boites |= await mises_en_relation.noter_raison(ctx, session, match, m, raison)
            plan.fixe = True

    # La demande.
    demande = donnees.get("demande") or {}
    texte = str(demande.get("texte") or "").strip()[:1500]
    if texte and ({"demande", "precision_demande"} & set(intentions)):
        boites |= await _demande(ctx, session, m, demande, texte, situation, langue, plan)
        if plan.exclusif:
            return boites
    if "annuler_demande" in intentions:
        boites |= await _annuler(session, m, situation, langue, plan)

    # Un expert probable : l'équipe décide (§ 3).
    if (donnees.get("expert_probable") and m.member_type != MemberType.EXPERT
            and p.expert_flagged_at is None):
        p.expert_flagged_at = maintenant()
        boites |= await admin.alerter(
            ctx, session, f"Expert probable : {membres.nom_complet(m)} (+{m.phone})"
                          f"{' — ' + p.role if p.role else ''}. « type +{m.phone} expert » "
                          "pour confirmer.")

    if "appel" in intentions and m.status == MemberStatus.ACTIVE:
        # Le lien part en texte fixe, après la réponse ; la voix fera le reste.
        code = await appels.creer(ctx, session, m.id)
        plan.apres.append((t("appel_lien", langue, lien=appels.lien(ctx, code),
                             jours=str(ctx.settings.call_link_days)), None))
        plan.notes.append("Il veut un appel : le lien de la salle d'appel part juste après ton "
                          "message. Dis-lui seulement, en une phrase, que tu lui envoies le lien.")
        plan.fixe = True

    if "question_proposition" in intentions:
        plan.notes.append("Il pose une question sur une proposition : réponds précisément avec ce "
                          "que dit la fiche anonyme ci-dessus (parcours, contexte de l'entreprise, "
                          "projets, ce que la personne apporte ou cherche), sans nom ni entreprise. "
                          "Ce que la fiche ne dit pas, dis-le simplement : tu ne le sais pas, ou tu "
                          "ne peux pas en dire plus avant l'accord des deux. Termine en l'invitant "
                          "à creuser s'il a d'autres questions, ou à dire s'il veut être présenté.")
        plan.repli = plan.repli or t("pas_plus", langue)
    if "question_service" in intentions:
        plan.notes.append("Il pose une question sur le fonctionnement de BeRing : réponds "
                          "simplement, avec ce que dit « Comment marche BeRing ».")
    return boites


async def _demande(ctx: Contexte, session: AsyncSession, m: Member, demande: dict[str, Any],
                   texte: str, situation: Situation, langue: str, plan: Plan) -> set[uuid.UUID]:
    if demande.get("massive"):
        plan.apres.append((t("demande_massive", langue), None))
        plan.exclusif = True
        return set()
    brouillon = (await session.get(MatchRequest, situation.brouillon_id, with_for_update=True)
                 if situation.brouillon_id else None)
    if brouillon is None:
        if situation.en_cours >= MAX_DEMANDES:
            plan.apres.append((t("trop_de_demandes", langue), None))
            plan.exclusif = True
            return set()
        brouillon = MatchRequest(id=uuid.uuid4(), member_id=m.id, status=RequestStatus.DRAFT,
                                 body=texte, clarifications=0, source="whatsapp")
        session.add(brouillon)
    else:
        brouillon.body = texte
    await suggestion.remplacer(session, m.id)
    question = str(demande.get("question") or "").strip()
    if not demande.get("assez_precise") and brouillon.clarifications == 0:
        # Vague (« développer mon entreprise ») : on lui montre d'abord les pistes
        # du cercle, il choisit celle à creuser (matching.explorer).
        brouillon.clarifications += 1
        await session.flush()
        await taches.explorer(session, brouillon.id)
        plan.notes.append(f"Sa demande est encore large : « {texte} ». Tu regardes les pistes "
                          "que le cercle peut lui offrir ; elles partent dans un message juste "
                          "après le tien. Dis-le-lui en une phrase, sans question et sans "
                          "annoncer de profil.")
        plan.repli = t("pistes_annonce", langue)
        plan.consigne_question = ("Ne pose aucune question : les pistes, et la question de "
                                  "savoir laquelle l'intéresse, partent juste après.")
        return set()
    if not demande.get("assez_precise") and question and brouillon.clarifications < MAX_PRECISIONS:
        brouillon.clarifications += 1
        plan.question = question[:300]
        plan.consigne_question = f"Pose-lui cette question sur sa demande : « {plan.question} »"
        plan.notes.append(f"Sa demande est notée, mais encore floue : « {texte} ».")
        plan.repli = plan.question
        return set()
    await matching.ouvrir(ctx, session, brouillon)
    plan.notes.append(f"Sa demande est enregistrée et la recherche est lancée : « {texte} ». "
                      "Dis-lui que tu regardes qui, dans le cercle, pourrait l'aider, et que tu "
                      "reviens vers lui ici. N'annonce aucun profil ni aucun délai.")
    plan.repli = t("recherche_lancee", langue)
    return set()


async def _annuler(session: AsyncSession, m: Member, situation: Situation, langue: str,
                   plan: Plan) -> set[uuid.UUID]:
    cible = (await session.execute(
        select(MatchRequest).where(MatchRequest.member_id == m.id,
                                   MatchRequest.status.in_([RequestStatus.DRAFT,
                                                            RequestStatus.OPEN,
                                                            RequestStatus.MATCHING]))
        .order_by(MatchRequest.created_at.desc()).limit(1).with_for_update())).scalar_one_or_none()
    if cible is None:
        return set()
    plan.notes.append(f"Sa demande « {cible.body} » est annulée, à sa demande.")
    plan.repli = t("demande_annulee", langue)
    return await mises_en_relation.annuler_demande(session, cible)


async def _inviter_accueil(ctx: Contexte, session: AsyncSession, m: Member, langue: str,
                           plan: Plan) -> bool:
    """
    Au premier contact, l'invitation à l'appel d'onboarding (§ 4.2) ; l'accueil
    en texte reste l'alternative (s'il répond par écrit, les questions suivent).
    """
    if m.status != MemberStatus.ACTIVE:
        return False
    code = await appels.creer(ctx, session, m.id)
    plan.apres.append((t("appel_accueil", langue, lien=appels.lien(ctx, code),
                         jours=str(ctx.settings.call_link_days)), None))
    plan.notes.append("Un lien pour un appel d'accueil de dix minutes part juste après ton "
                      "message : propose-lui en une phrase de faire connaissance par cet appel "
                      "(ou, s'il préfère, en écrivant ici). Le lien s'ouvre quand il veut : il n'y "
                      "a PAS de créneau à choisir. Ne lui pose AUCUNE autre question.")
    plan.repli = t("acces_active", langue) if plan.repli in (None, t("bienvenue", langue)) \
        else plan.repli
    return True


def _entree(p: MemberProfile) -> str:
    """
    Comment ouvrir le message : un compliment à CHAQUE question fait lourd
    (Alexandre, 2026-12-22). Une fois sur trois, un mot ; sinon, droit à la question.
    """
    if len(p.asked_fields or []) % 3 == 0:
        return "Commence par une courte réaction, simple et sincère, à ce qu'il vient de dire. "
    return ("Va DROIT à la question : ton message n'est QUE cette question. Ni compliment, ni "
            "commentaire, ni reformulation de sa réponse. (Seules exceptions : il t'a posé une "
            "question, réponds d'abord ; il te corrige, reconnais-le en trois mots.) ")


def _accueil(plan: Plan, p: MemberProfile, m: Member, langue: str) -> None:
    """La question d'accueil suivante, ou le résumé du profil quand il est prêt."""
    if "question_proposition" in plan.intentions or plan.consigne_question:
        return   # il creuse une proposition, ou sa demande appelle déjà autre chose
    if plan.question is None and not plan.fixe:
        # D'abord creuser ce qu'il vient de raconter ; assez d'éléments : question suivante.
        marque = (profil.relance_possible(p) if plan.approfondir and p.summary_sent_at is None
                  and "info_profil" in plan.intentions else None)
        if marque is not None:
            p.asked_fields = [*(p.asked_fields or []), marque]
            plan.question = plan.approfondir
            plan.consigne_question = (f"{_entree(p)}Pose-lui cette question, à ta façon : "
                                      f"« {plan.approfondir} »")
            plan.repli = plan.repli or plan.question
            return
        champ = profil.prochaine_question(p)
        if champ is not None:
            p.asked_fields = [*(p.asked_fields or []), champ]
            plan.question = t(profil.QUESTIONS[champ], langue)
            plan.consigne_question = (f"{_entree(p)}Pose-lui, naturellement, la question suivante :"
                                      f" {QUESTION_SELON.get(p.situation or '', {}).get(champ) or QUESTION_DECRITE[champ]}.")
            plan.repli = plan.repli or plan.question
            return
    if p.summary_sent_at is None and plan.question is None and profil.accueil_fini(p):
        p.summary_sent_at = maintenant()
        plan.apres.append((t("resume_profil", langue, lignes=profil.resume(p, m, langue)),
                           [("profil:ok", t("bouton_profil_ok", langue))]))
        plan.notes.append("Le résumé de son profil part juste après ton message, avec un bouton "
                          "pour le confirmer : annonce-le en UNE phrase simple, sans le recopier "
                          "ni commenter sa dernière réponse.")


# ── La rédaction ──────────────────────────────────────────────────────────────

async def _rediger(ctx: Contexte, membre_id: uuid.UUID, fil: list[LLMMessage], langue: str,
                   plan: Plan) -> str:
    repli = plan.repli or plan.question or t("repli", langue)
    if not fil or not ctx.llm.disponible(Role.WRITER):
        return repli
    async with ctx.sessions() as session:
        situation = await _situation(session, membre_id, langue)
        await session.commit()
    texte = situation.texte
    if plan.notes:
        texte += "\n\n## Ce qui vient de se passer\n\n" + "\n".join(f"- {n}" for n in plan.notes)
    texte += "\n\n## Ce que tu dois faire\n\n" + (
        f"- {plan.consigne_question}" if plan.consigne_question
        else "- Réponds à son message. Ne pose pas de question, sauf s'il en faut une pour le "
             "comprendre.")
    demande = LLMRequest(
        system=reponse.systeme(texte, langue), messages=fil, purpose="reponse_membre",
        member_id=membre_id, max_output_tokens=8000, effort="low")
    r = await ctx.llm.complete(Role.WRITER, demande)
    if not r.ok:
        return repli
    if questions.doubles(r.text):
        # Réécrit une fois ; si la reprise échoue, mieux vaut le premier jet que rien.
        reprise = await ctx.llm.complete(Role.WRITER, dataclasses.replace(
            demande, system=reponse.systeme(texte + "\n\n" + reponse.reprise(r.text), langue)))
        if reprise.ok and not questions.doubles(reprise.text):
            r = reprise
        else:
            logger.info("[tour] Deux questions dans un message, même réécrit (membre %s).",
                        membre_id)
    if profil.fuite(r.text, situation.a_taire):
        logger.warning("[tour] Réponse écartée : elle aurait trahi une identité (membre %s).",
                       membre_id)
        return t("pas_plus", langue)
    return r.text
