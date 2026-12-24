"""
L'équipe, sur WhatsApp (spécification § 5) : valider les propositions, gérer
les membres, régler la validation — sans outil lourd.

Un numéro d'`ADMIN_PHONES` ne passe ni par l'accord ni par l'analyse : ce qu'il
écrit est lu par ce module, de façon DÉTERMINISTE (aucun modèle ne décide à la
place de l'équipe). Tout ce qu'elle décide est gardé (`admin_actions`).

Commandes : voir `AIDE`. Un admin peut aussi répondre « en citant » le message
de validation : ✅ / ❌ / un commentaire libre (« plutôt quelqu'un de Gand »).
"""
from __future__ import annotations

import logging
import re
import uuid
from datetime import timedelta

from sqlalchemy import func, select, update

from bering.contexte import Contexte
from bering.core import telephone
from bering.core.temps import maintenant
from bering.db.models import (
    AdminAction,
    ConsentKind,
    Direction,
    Feedback,
    Match,
    MatchRequest,
    MatchStatus,
    Member,
    MemberStatus,
    MemberType,
    Message,
    MessageStatus,
    RequestStatus,
)
from bering.prompts import classement
from bering.services import (
    besoins,
    effacement,
    envoi,
    membres,
    mises_en_relation,
    profil,
    reglages,
    retours,
    taches,
)

logger = logging.getLogger(__name__)

VERSION_ACCORD_ADMIN = "admin-oral-2026-12"

AIDE = """Commandes de l'équipe :
✅ CODE — valider une proposition
❌ CODE raison — la refuser
attente — les propositions à valider
fiche +32… — le profil d'un membre
ajouter +32… Prénom Nom [fr|nl|en] [accord]
type +32… demandeur|hybride|expert
pause +32… / reprise +32…
validation on|off — valider ou non chaque proposition
stats — les chiffres du cercle
besoins [jours] — les profils qui manquent, à inviter en priorité
effacer +32… — effacer ses données (après sa demande par email)"""

_CODE = r"([A-Za-z0-9]{4})"
_OUI = re.compile(rf"^\s*(?:✅|ok|oui|valider?)\s*{_CODE}?\s*$", re.IGNORECASE)
_NON = re.compile(rf"^\s*(?:❌|non|refuser?)\s*{_CODE}?(?:\s*[:,–-]?\s*(.*))?$",
                  re.IGNORECASE | re.DOTALL)
# Un numéro tel qu'on le tape : « +32 475 11 22 33 », « 0475/11.22.33 ».
_NUMERO = re.compile(r"^\s*(\+?\d[\d\s./-]{5,}\d)(?:\s+(.*))?$", re.DOTALL)
_TYPES = {"demandeur": MemberType.SEEKER, "hybride": MemberType.HYBRID,
          "expert": MemberType.EXPERT}


async def traiter(ctx: Contexte, admin: Member, messages: list[Message]) -> set[uuid.UUID]:
    """Lit les messages d'un admin, agit, répond. Rend les boîtes touchées (admin compris)."""
    boites: set[uuid.UUID] = {admin.id}
    async with ctx.sessions() as session:
        admin = await session.get(Member, admin.id)
        assert admin is not None
        for message in messages:
            reponse, vises = await _commande(ctx, session, admin, message)
            boites |= vises
            if reponse:
                envoi.deposer(session, admin.id, reponse)
        await session.execute(update(Message).where(Message.id.in_([m.id for m in messages]))
                              .values(status=MessageStatus.DONE))
        await session.commit()
    return boites


async def _commande(ctx: Contexte, session, admin: Member,
                    message: Message) -> tuple[str | None, set[uuid.UUID]]:
    choix = (message.payload or {}).get("choix_id") or ""
    if choix.startswith("adm:"):
        _, decision, code = (choix.split(":") + ["", ""])[:3]
        return await _decider(ctx, session, admin, code, decision == "ok", None)

    texte = (message.body or "").strip()
    if not texte:
        return None, set()

    # Une réponse « en citant » le message de validation.
    cite = await _code_cite(session, message.reply_to) if message.reply_to else None
    oui, non = _OUI.match(texte), _NON.match(texte)
    if oui:
        code = oui.group(1) or cite
        return await _decider(ctx, session, admin, code, True, None) if code else (
            "Quel code ? (« ✅ K7M2 »)", set())
    if non:
        code, raison = non.group(1), (non.group(2) or "").strip()
        if cite and (code is None or await mises_en_relation.par_code(
                session, code, verrou=False) is None):
            # « ❌ trop loin » en citant : « trop » n'était pas un code.
            code, raison = cite, re.sub(r"^\s*(?:❌|non|refuser?)\s*", "", texte,
                                        flags=re.IGNORECASE)
        return await _decider(ctx, session, admin, code, False, raison) \
            if code else ("Quel code ? (« ❌ K7M2 raison »)", set())
    if cite:
        match = await mises_en_relation.par_code(session, cite)
        if match is not None:
            match.admin_comment = texte[:500]
            session.add(AdminAction(admin_id=admin.id, action="commentaire", match_id=match.id,
                                    comment=texte[:500]))
            return (f"Commentaire noté sur {cite}. « ✅ {cite} » pour valider, "
                    f"« ❌ {cite} » pour refuser.", set())

    mot, _, reste = texte.partition(" ")
    mot = mot.lower().strip()
    if mot == "attente":
        return await _attente(session), set()
    if mot == "stats":
        return await _stats(session), set()
    if mot == "besoins":
        jours = reste.strip()
        # Quatre chiffres au plus : au-delà, la date sortirait du calendrier.
        valide = jours.isascii() and jours.isdigit() and len(jours) <= 4 and int(jours) > 0
        return await besoins.bilan(session, int(jours) if valide else besoins.JOURS), set()
    if mot == "validation":
        return await _validation(ctx, session, admin, reste.strip().lower()), set()
    if mot == "ajouter":
        return await _ajouter(ctx, session, admin, reste), set()
    if mot in ("type", "pause", "reprise", "fiche", "effacer"):
        return await _membre(ctx, session, admin, mot, reste)
    return AIDE, set()


async def _code_cite(session, reply_to: str) -> str | None:
    """Le code de la proposition dont un admin cite le message de validation."""
    cite = (await session.execute(
        select(Message).where(Message.wa_message_id == reply_to,
                              Message.direction == Direction.OUT))).scalar_one_or_none()
    code = (cite.payload or {}).get("match") if cite is not None else None
    return str(code) if code else None


async def _decider(ctx: Contexte, session, admin: Member, code: str, oui: bool,
                   commentaire: str | None) -> tuple[str, set[uuid.UUID]]:
    match = await mises_en_relation.par_code(session, code)
    if match is None:
        return f"Aucune proposition « {code.upper()} ».", set()
    return await mises_en_relation.valider(ctx, session, match, admin, oui, commentaire)


async def _attente(session) -> str:
    lignes = (await session.execute(
        select(Match).where(Match.status == MatchStatus.AWAITING_ADMIN)
        .order_by(Match.answered_a_at))).scalars().all()
    if not lignes:
        return "Aucune proposition à valider."
    sortie = ["À valider :"]
    for m in lignes:
        a = await session.get(Member, m.member_a_id)
        b = await session.get(Member, m.member_b_id)
        sortie.append(f"• {m.code} — {membres.nom_complet(a)} → {membres.nom_complet(b)} "
                      f"({classement.verdict(m.score)})")
    return "\n".join(sortie)


async def _stats(session) -> str:
    def compte(colonne):
        return select(colonne, func.count()).group_by(colonne)

    mbr = dict((await session.execute(compte(Member.status).where(~Member.is_admin))).all())
    dem = dict((await session.execute(compte(MatchRequest.status))).all())
    mat = dict((await session.execute(compte(Match.status))).all())
    semaine = maintenant() - timedelta(days=7)
    presentes_7j = (await session.execute(
        select(func.count()).where(Match.introduced_at > semaine))).scalar_one()
    proactives_30j = (await session.execute(
        select(func.count()).where(Match.request_id.is_(None),
                                   Match.proposed_a_at > maintenant() - timedelta(days=30)))
                      ).scalar_one()
    demandes, recus, eus, moyenne = (await session.execute(select(
        func.count(), func.count(Feedback.answered_at),
        func.count().filter(Feedback.happened.is_(True)), func.avg(Feedback.rating)))).one()

    def ligne(d: dict) -> str:
        return ", ".join(f"{k.value} {v}" for k, v in sorted(d.items())) or "aucun"

    note = f", note moyenne {float(moyenne):.1f}/5".replace(".", ",") if moyenne else ""
    return (f"Membres : {ligne(mbr)}\nDemandes : {ligne(dem)}\nPropositions : {ligne(mat)}\n"
            f"Mises en relation sur 7 jours : {presentes_7j}\n"
            f"Propositions proactives sur 30 jours : {proactives_30j}\n"
            f"Retours : {demandes} demandés, {recus} reçus, {eus} rencontres confirmées{note}")


async def _validation(ctx: Contexte, session, admin: Member, valeur: str) -> str:
    if valeur in ("on", "oui", "off", "non"):
        actif = valeur in ("on", "oui")
        await reglages.ecrire(session, reglages.VALIDATION_ADMIN, actif)
        session.add(AdminAction(admin_id=admin.id, action=f"validation_{'on' if actif else 'off'}"))
        return ("Validation activée : chaque proposition acceptée par A passe par l'équipe."
                if actif else "Validation désactivée : les propositions acceptées partent "
                              "directement chez B.")
    actif = await reglages.validation_admin(session, ctx.settings.admin_validation_default)
    return f"Validation {'activée' if actif else 'désactivée'}. « validation on » ou « validation off »."


async def _trouver(session, brut: str) -> Member | None:
    try:
        numero = telephone.normaliser(brut)
    except telephone.NumeroInvalide:
        return None
    return (await session.execute(select(Member).where(Member.phone == numero))).scalar_one_or_none()


def _numero_et_reste(texte: str) -> tuple[str | None, list[str]]:
    """Le numéro en tête (espaces permis), puis les mots qui suivent."""
    trouve = _NUMERO.match(texte)
    if trouve is None:
        mots = texte.split()
        return (mots[0] if mots else None), mots[1:]
    return trouve.group(1), (trouve.group(2) or "").split()


async def _ajouter(ctx: Contexte, session, admin: Member, reste: str) -> str:
    """ajouter +32470… Prénom Nom [fr|nl|en] [accord]"""
    brut, mots = _numero_et_reste(reste)
    if not brut:
        return "Usage : ajouter +32470123456 Prénom Nom [fr|nl|en] [accord]"
    try:
        numero = telephone.normaliser(brut)
    except telephone.NumeroInvalide:
        return f"Numéro invalide : {brut}"
    accord = any(m.lower() == "accord" for m in mots)
    langue = next((m.lower() for m in mots if m.lower() in ("fr", "nl", "en")), None)
    noms = [m for m in mots if m.lower() not in ("fr", "nl", "en", "accord")]
    membre = await membres.trouver_ou_creer(session, numero, source="admin", admins=ctx.admins)
    if noms:
        membre.first_name = noms[0]
        if len(noms) > 1:
            membre.last_name = " ".join(noms[1:])
    if langue:
        membre.preferred_language = langue
        membre.languages = sorted(set(membre.languages or []) | {langue})
    if accord:
        await membres.consentir(session, membre.id, ConsentKind.WHATSAPP_CONTACT, accorde=True,
                                version=VERSION_ACCORD_ADMIN, source="admin")
    session.add(AdminAction(admin_id=admin.id, action="ajouter_membre", target_member_id=membre.id))
    return (f"Membre ajouté : {membres.nom_complet(membre)} (+{numero})."
            + (" Accord WhatsApp noté : un modèle de message peut lui être envoyé."
               if accord else " Sans accord WhatsApp : la personne doit écrire en premier."))


async def _membre(ctx: Contexte, session, admin: Member, commande: str,
                  reste: str) -> tuple[str, set[uuid.UUID]]:
    brut, mots = _numero_et_reste(reste)
    if not brut:
        return f"Usage : {commande} +32470123456" + (" expert" if commande == "type" else ""), set()
    membre = await _trouver(session, brut)
    if membre is None:
        return f"Aucun membre pour {brut}.", set()
    nom = membres.nom_complet(membre)
    if commande == "fiche":
        return await _fiche(session, membre), set()
    if commande == "effacer":
        return await _effacer(session, admin, membre, mots)
    if commande == "type":
        nouveau = _TYPES.get(mots[0].lower()) if mots else None
        if nouveau is None:
            return "Usage : type +32470123456 demandeur|hybride|expert", set()
        membre.member_type = nouveau
        session.add(AdminAction(admin_id=admin.id, action="changer_type",
                                target_member_id=membre.id, comment=nouveau.value))
        return f"{nom} est maintenant {nouveau.value}.", set()
    if commande == "pause":
        membre.status = MemberStatus.PAUSED
        session.add(AdminAction(admin_id=admin.id, action="pause", target_member_id=membre.id))
        return f"{nom} est en pause : plus de propositions vers lui.", set()
    membre.status = MemberStatus.ACTIVE
    session.add(AdminAction(admin_id=admin.id, action="reprise", target_member_id=membre.id))
    await relancer_ouvertes(session, membre.id)
    return f"{nom} est de nouveau actif.", set()


async def _fiche(session, membre: Member) -> str:
    """Le profil, les retours reçus (commentaires compris : l'équipe les lit), la mémoire."""
    p = await profil.obtenir(session, membre.id)
    type_ = membre.member_type.value if membre.member_type else "—"
    lignes = [f"{membres.nom_complet(membre)} (+{membre.phone}) — {membre.status.value}, {type_}",
              profil.resume(p, membre, "fr") or "(profil vide)"]
    if p.company and not p.role:
        lignes.append(f"Entreprise : {p.company}")
    recus = await retours.recus(session, membre.id)
    if recus:
        notes = [r.rating for r in recus if r.happened and r.rating]
        moyenne = (f", {sum(notes) / len(notes):.1f}/5".replace(".", ",") if notes else "")
        lignes.append(f"Retours reçus : {len(recus)} ({sum(1 for r in recus if r.happened)} "
                      f"rencontre(s) confirmée(s){moyenne})")
        lignes += [f"• « {r.comment[:200]} »" for r in recus if r.comment][:3]
    if p.memory:
        lignes.append(f"Mémoire : {p.memory[:600]}")
    if p.proactive_checked_at:
        lignes.append(f"Revu pour une proposition proactive le {p.proactive_checked_at:%d/%m/%Y}")
    return "\n".join(lignes)


async def _effacer(session, admin: Member, membre: Member,
                   mots: list[str]) -> tuple[str, set[uuid.UUID]]:
    """effacer +32… confirmer — irréversible : sans « confirmer », on dit seulement ce qui partira."""
    if membre.is_admin:
        return "Un membre de l'équipe ne s'efface pas ici (retirez-le d'ADMIN_PHONES).", set()
    if membre.status == MemberStatus.DELETED:
        return f"Les données de +{membre.phone} sont déjà effacées.", set()
    if not any(m.lower() == "confirmer" for m in mots):
        return (f"Effacer DÉFINITIVEMENT les données de {membres.nom_complet(membre)} "
                f"(+{membre.phone}) ? Messages, profil, mémoire, demandes, noms et email ; "
                f"ses propositions en cours tombent. Seuls restent son numéro (pour ne plus lui "
                f"écrire) et le registre de ses accords. Pour confirmer : "
                f"« effacer +{membre.phone} confirmer »"), set()
    bilan = await effacement.effacer(session, membre)
    session.add(AdminAction(admin_id=admin.id, action="effacer", target_member_id=membre.id))
    return (f"Données de +{membre.phone} effacées : {bilan.messages} message(s), "
            f"{bilan.demandes} demande(s), {bilan.annulees} proposition(s) en cours annulée(s). "
            f"Pensez à lui confirmer l'effacement par email."), bilan.vises or set()


async def relancer_ouvertes(session, membre_id: uuid.UUID) -> None:
    """Les demandes ouvertes d'un membre qui revient : recherchées de nouveau."""
    for demande_id in (await session.execute(
            select(MatchRequest.id).where(MatchRequest.member_id == membre_id,
                                          MatchRequest.status == RequestStatus.OPEN))).scalars():
        await taches.chercher(session, demande_id)


async def alerter(ctx: Contexte, session, texte: str) -> set[uuid.UUID]:
    """Un message à toute l'équipe (expert probable, demande de suppression…)."""
    vises: set[uuid.UUID] = set()
    for admin in await membres.admins_en_base(session, ctx.admins):
        envoi.deposer(session, admin.id, texte)
        vises.add(admin.id)
    return vises
