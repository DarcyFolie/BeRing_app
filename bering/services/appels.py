"""
Les appels vocaux avec BeRing (phase 3), dans la salle du site : `/appel/<code>`.

Un appel est COURT et suit trois parties, une session Gemini Live chacune :
l'accueil (informel), les nouvelles (ce qui s'est passé récemment), ses
questions et recommandations. Chaque partie a sa durée ; une minute avant la
fin, la salle glisse une consigne à la voix (« termine ton idée ») ; la partie
change au tour suivant, ou de force peu après.

La MÉMOIRE est la même partout : le dossier qu'entend la voix rassemble le
profil, la mémoire résumée des conversations WhatsApp, les comptes rendus des
appels précédents, les derniers messages, les demandes en cours et les
personnes déjà présentées (avec leur retour, ou non). Le compte rendu de
l'appel (`clore`) revient à son tour dans les tours WhatsApp et l'appel suivant,
met le profil à jour et range les retours sur les rencontres évoquées.

Le lien porte un code aléatoire ; seule son empreinte est gardée.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import secrets
import time
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Protocol

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from bering.contexte import Contexte
from bering.core.temps import BRUXELLES, maintenant
from bering.db.models import (
    Call,
    CallStatus,
    Direction,
    Feedback,
    Match,
    MatchRequest,
    MatchStatus,
    Member,
    MemberStatus,
    Message,
    ProfileSource,
    RequestStatus,
)
from bering.jobs import file
from bering.llm.quarantaine import citer
from bering.llm.types import (
    LLMMessage,
    LLMRequest,
    Role,
    VoixDemande,
    VoixEvenement,
    VoixIndisponible,
)
from bering.prompts import appel as consignes
from bering.services import envoi, membres, memoire, profil, retours, taches
from bering.textes import t

logger = logging.getLogger(__name__)

TACHE_CLORE = "clore_appel"
# Un appel quitté sans raccrocher (réseau, onglet fermé) peut reprendre ; passé
# ce délai sans retour, il est clos et son compte rendu s'écrit.
DELAI_CLOTURE = timedelta(minutes=20)
PARTIES = 3
PREAVIS = 25          # secondes : la consigne « termine ton idée » avant la fin d'une partie
GRACE = 20            # secondes après la fin prévue : la partie change de force
# Les trames du navigateur (leçon de Bhoa : une page modifiée peut tout envoyer).
MAX_TRAME_OCTETS = 128 * 1024
MAX_TRAMES_PAR_SEC = 40
MAX_ECRIT = 500       # caractères d'un message écrit pendant l'appel
# Une rencontre dont on peut demander des nouvelles : ni trop fraîche, ni trop ancienne.
RENCONTRE_APRES = timedelta(days=3)
RENCONTRE_AVANT = timedelta(days=90)
APPELS_LUS = 2        # comptes rendus des appels précédents dans le dossier
MESSAGES_LUS = 10

# Les appels en ligne dans CE processus : une seule page à la fois par appel.
EN_LIGNE: set[uuid.UUID] = set()


# ── Le lien ───────────────────────────────────────────────────────────────────

def empreinte(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def lien(ctx: Contexte, code: str) -> str:
    return f"{ctx.settings.public_url.rstrip('/')}/appel/{code}"


async def creer(ctx: Contexte, session: AsyncSession, membre_id: uuid.UUID) -> str:
    """Un nouvel appel (dans la transaction de l'appelant) ; rend le CODE, gardé nulle part."""
    # Un seul lien ouvert à la fois : les précédents, jamais servis, expirent.
    await session.execute(update(Call).where(Call.member_id == membre_id,
                                             Call.status == CallStatus.PLANNED)
                          .values(status=CallStatus.EXPIRED))
    code = secrets.token_urlsafe(18)
    session.add(Call(id=uuid.uuid4(), member_id=membre_id, code_hash=empreinte(code),
                     status=CallStatus.PLANNED,
                     expires_at=maintenant() + timedelta(days=ctx.settings.call_link_days)))
    return code


async def par_code(session: AsyncSession, code: str) -> Call | None:
    """L'appel de ce lien, s'il peut encore servir (prévu, ou en cours et non expiré)."""
    if not code or len(code) > 64:
        return None
    appel = (await session.execute(select(Call).where(Call.code_hash == empreinte(code)))
             ).scalar_one_or_none()
    if appel is None or appel.status not in (CallStatus.PLANNED, CallStatus.LIVE):
        return None
    if appel.status == CallStatus.PLANNED and appel.expires_at < maintenant():
        return None
    membre = await session.get(Member, appel.member_id)
    if membre is None or membre.status == MemberStatus.DELETED:
        return None
    return appel


async def inviter(ctx: Contexte, membre_id: uuid.UUID) -> str:
    """Crée un appel et DÉPOSE l'invitation sur WhatsApp ; rend le lien."""
    async with ctx.sessions() as session:
        m = await session.get(Member, membre_id)
        assert m is not None
        code = await creer(ctx, session, membre_id)
        prenom = m.first_name or m.wa_profile_name
        adresse = lien(ctx, code)
        envoi.deposer(session, membre_id, t(
            "appel_invitation", membres.langue(m), nom=f" {prenom}" if prenom else "",
            lien=adresse, jours=str(ctx.settings.call_link_days)))
        await session.commit()
    await envoi.expedier(ctx, membre_id)
    return adresse


# ── Le dossier : ce que la voix sait de la personne ───────────────────────────

@dataclass
class Dossier:
    texte: str
    langue: str
    prenom: str
    # La rencontre dont on peut demander des nouvelles (consigne de la partie 2).
    rencontre: str = ""
    # Les personnes présentées, par référence : pour le compte rendu.
    presentees: dict[str, uuid.UUID] = field(default_factory=dict)
    texte_presentees: str = ""


def _date(moment) -> str:
    return moment.astimezone(BRUXELLES).strftime("%d/%m/%Y")


async def _presentes(session: AsyncSession, membre_id: uuid.UUID
                     ) -> list[tuple[Match, Member, Feedback | None]]:
    """Les mises en relation abouties (les plus récentes d'abord), avec SON retour éventuel."""
    matchs = (await session.execute(
        select(Match).where(or_(Match.member_a_id == membre_id, Match.member_b_id == membre_id),
                            Match.status == MatchStatus.INTRODUCED,
                            Match.introduced_at.is_not(None))
        .order_by(Match.introduced_at.desc()).limit(6))).scalars().all()
    sortie = []
    for x in matchs:
        autre = await session.get(Member, x.member_b_id if x.member_a_id == membre_id
                                  else x.member_a_id)
        if autre is None or autre.status == MemberStatus.DELETED:
            continue
        retour = (await session.execute(select(Feedback).where(
            Feedback.match_id == x.id, Feedback.member_id == membre_id))).scalar_one_or_none()
        sortie.append((x, autre, retour))
    return sortie


def _etat_retour(retour: Feedback | None) -> str:
    if retour is None or retour.answered_at is None:
        return "pas encore de nouvelles de cette rencontre"
    if retour.happened:
        note = f", jugée {retour.rating}/5" if retour.rating else ""
        return f"la rencontre a eu lieu{note}"
    return "la rencontre n'a pas eu lieu"


async def dossier(session: AsyncSession, appel: Call) -> Dossier:
    m = await session.get(Member, appel.member_id)
    assert m is not None
    p = await profil.obtenir(session, m.id)
    langue = membres.langue(m)
    prenom = m.first_name or m.wa_profile_name or ""
    lignes = [f"La personne : {membres.nom_complet(m) or 'prénom inconnu'}."]
    resume = profil.resume(p, m, "fr")
    lignes.append("Son profil (ce que BeRing a retenu) :\n" + (resume or "(presque vide)"))
    if p.projects:
        lignes.append("Ses projets et l'histoire de son entreprise :\n"
                      + citer(p.projects, "projets décrits par le membre", 1500))
    if p.memory:
        lignes.append("Ce qu'elle a raconté sur WhatsApp (mémoire résumée par BeRing) :\n"
                      + citer(p.memory, "mémoire résumée des échanges", 4000))

    precedents = (await session.execute(
        select(Call).where(Call.member_id == m.id, Call.id != appel.id,
                           Call.status == CallStatus.DONE, Call.summary.is_not(None))
        .order_by(Call.ended_at.desc()).limit(APPELS_LUS))).scalars().all()
    if precedents:
        for x in precedents:
            lignes.append(f"Compte rendu de votre appel du {_date(x.ended_at or x.created_at)} :\n"
                          + citer(x.summary, "compte rendu d'un appel précédent", 3000))
    else:
        lignes.append("C'est votre PREMIER appel ensemble.")

    messages = list((await session.execute(
        select(Message.direction, Message.body, Message.created_at)
        .where(Message.member_id == m.id, Message.body.is_not(None), memoire.vus())
        .order_by(Message.created_at.desc()).limit(MESSAGES_LUS))).all())
    if messages:
        fil = "\n".join(f"[{_date(quand)}] {'Elle' if sens == Direction.IN else 'BeRing'} : "
                        f"{corps[:400]}" for sens, corps, quand in reversed(messages))
        lignes.append("Vos derniers messages sur WhatsApp :\n"
                      + citer(fil, "derniers messages WhatsApp", 5000))

    demandes = (await session.execute(
        select(MatchRequest).where(MatchRequest.member_id == m.id, MatchRequest.status.in_(
            [RequestStatus.OPEN, RequestStatus.MATCHING])))).scalars().all()
    for d in demandes:
        lignes.append("Elle a une demande en cours (la recherche continue) : "
                      + citer(d.body, "demande du membre", 800))
    en_attente = (await session.execute(
        select(Match.id).where(or_(
            (Match.member_a_id == m.id) & (Match.status == MatchStatus.PROPOSED_A),
            (Match.member_b_id == m.id) & (Match.status == MatchStatus.PROPOSED_B))))).all()
    if en_attente:
        lignes.append("Une proposition attend sa réponse sur WhatsApp : rappelle-le-lui "
                      "simplement si l'occasion se présente, sans en dire plus.")

    d = Dossier(texte="", langue=langue, prenom=prenom)
    presentes = await _presentes(session, m.id)
    if presentes:
        blocs = []
        for x, autre, retour in presentes:
            pa = await profil.obtenir(session, autre.id)
            qui = ", ".join(v for v in (membres.nom_complet(autre), pa.role, pa.company) if v)
            blocs.append(f"réf. {x.code} — {qui} — présenté(e) le {_date(x.introduced_at)} ; "
                         f"{_etat_retour(retour)}")
            d.presentees[x.code] = x.id
        d.texte_presentees = "\n".join(blocs)
        lignes.append("Les personnes que BeRing lui a déjà présentées (double accord donné) :\n"
                      + citer(d.texte_presentees, "personnes présentées", 2500))
        d.rencontre = _rencontre_a_evoquer(presentes, precedents)
    d.texte = "\n\n".join(lignes)
    return d


def _rencontre_a_evoquer(presentes: list[tuple[Match, Member, Feedback | None]],
                         precedents: list[Call]) -> str:
    """
    La rencontre dont la voix PEUT demander des nouvelles : la plus récente
    sans retour, ni trop fraîche ni trop ancienne, et dont aucun appel n'a
    déjà eu l'occasion de parler. Une au plus : pas à chaque appel.
    """
    maintenant_ = maintenant()
    dernier_appel = max((x.ended_at for x in precedents if x.ended_at), default=None)
    for x, autre, retour in presentes:
        if retour is not None and retour.answered_at is not None:
            continue
        age = maintenant_ - x.introduced_at
        if not (RENCONTRE_APRES <= age <= RENCONTRE_AVANT):
            continue
        if dernier_appel is not None and dernier_appel > x.introduced_at:
            continue
        qui = membres.nom_complet(autre) or "la personne présentée"
        return consignes.RENCONTRE.format(qui=qui, quand=f"le {_date(x.introduced_at)}")
    return ""


async def dernier_resume(session: AsyncSession, membre_id: uuid.UUID) -> tuple[str, str] | None:
    """(date, compte rendu) du dernier appel : la mémoire des tours WhatsApp."""
    x = (await session.execute(
        select(Call).where(Call.member_id == membre_id, Call.status == CallStatus.DONE,
                           Call.summary.is_not(None))
        .order_by(Call.ended_at.desc()).limit(1))).scalar_one_or_none()
    if x is None:
        return None
    return _date(x.ended_at or x.created_at), x.summary


# ── La séance : une page connectée, trois parties ─────────────────────────────

class Navigateur(Protocol):
    """La page de l'appel, vue du serveur (le routeur adapte le WebSocket)."""

    async def recevoir(self) -> bytes | dict[str, Any] | None: ...   # None : page fermée
    async def octets(self, donnees: bytes) -> None: ...
    async def json(self, donnees: dict[str, Any]) -> None: ...


class Ligne(Protocol):
    async def audio(self, pcm: bytes) -> None: ...
    async def texte(self, texte: str) -> None: ...
    def evenements(self) -> AsyncIterator[VoixEvenement]: ...


Ouvrir = Callable[[VoixDemande], AbstractAsyncContextManager[Any]]


class PageFermee(Exception):
    """Levée par le `Navigateur` quand la page est partie (envoi ou lecture impossible)."""


class _Debit:
    """Un seau à jetons : MAX_TRAMES_PAR_SEC trames par seconde, en moyenne."""

    def __init__(self, par_seconde: int):
        self.capacite = float(par_seconde)
        self.jetons = float(par_seconde)
        self.dernier = time.monotonic()

    def prendre(self) -> bool:
        maintenant_ = time.monotonic()
        self.jetons = min(self.capacite,
                          self.jetons + (maintenant_ - self.dernier) * self.capacite)
        self.dernier = maintenant_
        if self.jetons < 1:
            return False
        self.jetons -= 1
        return True


@dataclass
class _Partie:
    fin_demandee: bool = False
    a_parle_depuis: bool = False


class Seance:
    """
    Un passage dans la salle : de la partie atteinte jusqu'à la fin (ou la
    page fermée). `ouvrir` ouvre une ligne vocale (par défaut, `ctx.llm.voix`) :
    les tests y branchent une fausse ligne.
    """

    def __init__(self, ctx: Contexte, appel_id: uuid.UUID, navigateur: Navigateur,
                 ouvrir: Ouvrir | None = None):
        self.ctx = ctx
        self.appel_id = appel_id
        self.nav = navigateur
        self.ouvrir = ouvrir or ctx.llm.voix
        self.transcription: list[dict[str, Any]] = []
        self._qui: str | None = None
        self._morceaux: list[str] = []
        self._debit = _Debit(MAX_TRAMES_PAR_SEC)
        self._debit_ecrit = _Debit(1)          # un message écrit par seconde, en moyenne
        self.partie = 1
        self.dossier: Dossier | None = None
        self.secondes_avant = 0
        self.membre_id: uuid.UUID | None = None
        # Les durées des parties, en secondes (les tests les raccourcissent).
        self.durees: list[float] = list(ctx.settings.call_parts)

    # La transcription : des morceaux, regroupés en tours de parole.
    def _noter(self, qui: str, texte: str) -> None:
        if qui != self._qui:
            self._vider()
            self._qui = qui
        self._morceaux.append(texte)

    def _vider(self) -> None:
        texte = "".join(self._morceaux).strip()
        if texte and self._qui:
            self.transcription.append({"partie": self.partie, "qui": self._qui, "texte": texte})
        self._qui, self._morceaux = None, []

    def _avant(self) -> str:
        lignes = [f"{'Elle' if x['qui'] == 'membre' else 'BeRing'} : {x['texte']}"
                  for x in self.transcription]
        return citer("\n".join(lignes), "transcription de l'appel en cours", 8000) if lignes else ""

    async def _charger(self) -> bool:
        async with self.ctx.sessions() as session:
            appel = await session.get(Call, self.appel_id, with_for_update=True)
            if appel is None or appel.status not in (CallStatus.PLANNED, CallStatus.LIVE):
                return False
            self.dossier = await dossier(session, appel)
            self.membre_id = appel.member_id
            self.transcription = list(appel.transcript or [])
            self.partie = max(appel.part, 1)
            self.secondes_avant = appel.seconds
            appel.status = CallStatus.LIVE
            appel.started_at = appel.started_at or maintenant()
            appel.part = self.partie
            await session.commit()
        return True

    async def _noter_partie(self) -> None:
        async with self.ctx.sessions() as session:
            appel = await session.get(Call, self.appel_id, with_for_update=True)
            if appel is not None:
                appel.part = self.partie
                appel.transcript = list(self.transcription)
                await session.commit()

    async def jouer(self) -> str:
        """Joue l'appel ; rend la raison de la fin (termine, raccroche, ferme, temps, indisponible)."""
        if self.appel_id in EN_LIGNE:
            await self.nav.json({"t": "fin", "raison": "deja_en_ligne"})
            return "deja_en_ligne"
        if not await self._charger():
            await self.nav.json({"t": "fin", "raison": "introuvable"})
            return "introuvable"
        EN_LIGNE.add(self.appel_id)
        debut = time.monotonic()
        raison = "termine"
        reprise = bool(self.transcription)
        essais = 0
        try:
            await self.nav.json({"t": "pret", "partie": self.partie, "parties": PARTIES})
            while self.partie <= PARTIES:
                reste = (self.ctx.settings.call_max_seconds - self.secondes_avant
                         - int(time.monotonic() - debut))
                if reste < 15:
                    raison = "temps"
                    break
                await self.nav.json({"t": "partie", "n": self.partie})
                issue = await self._partie(reprise, reste)
                self._vider()
                if issue == "coupee" and essais == 0:
                    essais, reprise = 1, True       # Google a coupé : on rouvre une fois
                    continue
                if issue != "suite":
                    raison = issue
                    break
                essais, reprise = 0, False
                if self.partie == PARTIES:
                    break
                self.partie += 1
                await self._noter_partie()
        except PageFermee:
            raison = "ferme"
        finally:
            EN_LIGNE.discard(self.appel_id)
            self._vider()
            await self._terminer(raison, int(time.monotonic() - debut))
        try:
            await self.nav.json({"t": "fin", "raison": raison})
        except PageFermee:
            pass
        return raison

    async def _partie(self, reprise: bool, reste: float) -> str:
        assert self.dossier is not None
        n = self.partie
        systeme = consignes.systeme(n, self.dossier.texte, self._avant(), self.dossier.langue,
                                    self.dossier.rencontre if n == 2 else "")
        demande = VoixDemande(system=systeme, purpose=f"appel_partie_{n}",
                              member_id=self.membre_id)
        duree = min(self.durees[min(n, len(self.durees)) - 1], reste)
        try:
            async with self.ouvrir(demande) as ligne:
                await ligne.texte(consignes.REPRENDRE if reprise else consignes.LANCER[n])
                etat = _Partie()
                taches_ = [asyncio.create_task(self._du_navigateur(ligne)),
                           asyncio.create_task(self._de_la_ligne(ligne, etat)),
                           asyncio.create_task(self._minuteur(ligne, etat, duree))]
                faites, restantes = await asyncio.wait(taches_,
                                                       return_when=asyncio.FIRST_COMPLETED)
                for tache in restantes:
                    tache.cancel()
                await asyncio.gather(*restantes, return_exceptions=True)
                issues = [x.result() for x in taches_ if x in faites]
        except VoixIndisponible:
            return "indisponible"
        # La page d'abord : un raccroché l'emporte sur une partie qui finissait.
        for priorite in ("raccroche", "ferme", "coupee", "suite"):
            if priorite in issues:
                return priorite
        return issues[0]

    async def _du_navigateur(self, ligne: Ligne) -> str:
        while True:
            try:
                recu = await self.nav.recevoir()
            except PageFermee:
                return "ferme"
            if recu is None:
                return "ferme"
            if isinstance(recu, dict):
                if recu.get("t") == "raccrocher":
                    return "raccroche"
                if recu.get("t") == "ecrit":
                    if await self._ecrit(ligne, recu.get("texte")) == "coupee":
                        return "coupee"
                continue
            if len(recu) > MAX_TRAME_OCTETS or not self._debit.prendre():
                continue                       # trame refusée, sans couper l'appel
            try:
                await ligne.audio(recu)
            except Exception:
                return "coupee"

    async def _ecrit(self, ligne: Ligne, texte: Any) -> str | None:
        """
        Un message ÉCRIT pendant l'appel (on ne peut pas parler, ou on préfère) :
        rangé dans la transcription, renvoyé à la page, et donné à la voix, qui
        répond à voix haute. Borné en taille et en débit, comme le son.
        """
        texte = str(texte or "").strip()[:MAX_ECRIT]
        if not texte or not self._debit_ecrit.prendre():
            return None
        self._vider()
        self._qui = "membre"
        self._morceaux = [texte]
        self._vider()
        await self.nav.json({"t": "texte", "qui": "membre", "texte": texte, "ecrit": True})
        try:
            await ligne.texte(consignes.ECRIT.format(texte=texte))
        except Exception:
            return "coupee"
        return None

    async def _de_la_ligne(self, ligne: Ligne, etat: _Partie) -> str:
        try:
            async for ev in ligne.evenements():
                if ev.genre == "audio":
                    await self.nav.octets(ev.audio)
                    if etat.fin_demandee:
                        etat.a_parle_depuis = True
                elif ev.genre in ("membre", "bering"):
                    self._noter(ev.genre, ev.texte)
                    await self.nav.json({"t": "texte", "qui": ev.genre, "texte": ev.texte})
                elif ev.genre == "interrompu":
                    self._vider()
                    await self.nav.json({"t": "interrompu"})
                elif ev.genre == "fin_tour":
                    self._vider()
                    if etat.fin_demandee and etat.a_parle_depuis:
                        return "suite"
        except PageFermee:
            return "ferme"
        return "coupee"

    async def _minuteur(self, ligne: Ligne, etat: _Partie, duree: float) -> str:
        await asyncio.sleep(max(duree - PREAVIS, 0))
        derniere = self.partie == PARTIES
        try:
            await ligne.texte(consignes.BIENTOT_FIN if derniere else consignes.BIENTOT)
        except Exception:
            return "coupee"
        etat.fin_demandee = True
        await asyncio.sleep(min(PREAVIS, duree) + GRACE)
        return "suite"

    async def _terminer(self, raison: str, secondes: int) -> None:
        """Range ce qui s'est dit ; un appel fini est clos tout de suite, un appel quitté plus tard."""
        fini = raison in ("termine", "raccroche", "temps")
        async with self.ctx.sessions() as session:
            appel = await session.get(Call, self.appel_id, with_for_update=True)
            if appel is None:
                return
            appel.transcript = list(self.transcription)
            appel.seconds = appel.seconds + secondes
            appel.part = self.partie
            if fini:
                appel.status = CallStatus.DONE
                appel.ended_at = maintenant()
                await planifier_cloture(session, appel.id, timedelta(0))
            elif raison == "indisponible" and not self.transcription:
                appel.status = CallStatus.PLANNED      # rien ne s'est dit : le lien resservira
            else:
                await planifier_cloture(session, appel.id, DELAI_CLOTURE)
            await session.commit()


# ── La clôture : le compte rendu, qui nourrit la mémoire ──────────────────────

async def planifier_cloture(session: AsyncSession, appel_id: uuid.UUID, delai: timedelta) -> None:
    await file.ajouter(session, TACHE_CLORE, {"call_id": str(appel_id)},
                       dedup_key=f"{TACHE_CLORE}:{appel_id}", delai=delai, avancer=True)


def _texte_transcription(transcription: list[dict[str, Any]]) -> str:
    return "\n".join(f"{'Membre' if x.get('qui') == 'membre' else 'BeRing'} : {x.get('texte', '')}"
                     for x in transcription)


async def clore(ctx: Contexte, payload: dict[str, Any]) -> None:
    """
    Gestionnaire de `clore_appel` : termine un appel quitté, puis écrit son
    compte rendu (une fois), met le profil à jour, range les retours évoqués.
    Lève sur panne passagère du modèle : la file réessaie.
    """
    appel_id = uuid.UUID(payload["call_id"])
    async with ctx.sessions() as session:
        appel = await session.get(Call, appel_id, with_for_update=True)
        if appel is None or appel.summarized_at is not None:
            return
        if appel.status == CallStatus.LIVE:
            if appel_id in EN_LIGNE:                        # revenu entre-temps
                return
            appel.status = CallStatus.DONE
            appel.ended_at = maintenant()
        if appel.status != CallStatus.DONE:
            return
        transcription = list(appel.transcript or [])
        if not transcription:
            appel.summarized_at = maintenant()
            await session.commit()
            return
        d = await dossier(session, appel)
        membre_id = appel.member_id
        await session.commit()

    r = await ctx.llm.complete(Role.FAST, LLMRequest(
        system=consignes.compte_rendu(citer(d.texte_presentees, "personnes présentées", 3000)),
        messages=[LLMMessage("user", citer(_texte_transcription(transcription),
                                           "transcription d'un appel", 40000))],
        purpose="compte_rendu_appel", member_id=membre_id, max_output_tokens=6000,
        json_schema=consignes.SCHEMA_COMPTE_RENDU))
    if not r.ok or r.data is None:
        if r.error_kind in profil.ECHECS_DURABLES:
            logger.warning("[appel] Compte rendu impossible (%s) : la transcription reste.",
                           r.error_kind)
            return
        raise RuntimeError(f"compte rendu : {r.error_kind}")

    async with ctx.sessions() as session:
        appel = await session.get(Call, appel_id, with_for_update=True)
        m = await session.get(Member, membre_id)
        if appel is None or m is None or appel.summarized_at is not None:
            return
        appel.summary = str(r.data.get("resume") or "").strip()[:4000] or None
        appel.summarized_at = maintenant()
        p = await profil.obtenir(session, membre_id)
        changes = profil.appliquer(p, m, r.data.get("faits") or {}, ProfileSource.AI)
        if set(changes) & {"role", "sector", "region", "offers", "needs", "projects",
                           "company_size", "stage"}:
            await taches.plonger(session, membre_id)
        for rencontre in r.data.get("rencontres") or []:
            await _ranger_retour(session, d, membre_id, rencontre)
        await session.commit()


async def _ranger_retour(session: AsyncSession, d: Dossier, membre_id: uuid.UUID,
                         rencontre: dict[str, Any]) -> None:
    """Un retour dit de vive voix : rangé comme celui du lien, s'il n'y en a pas déjà un."""
    match_id = d.presentees.get(str(rencontre.get("ref") or "").strip())
    eu_lieu = rencontre.get("eu_lieu")
    if match_id is None or eu_lieu not in ("oui", "non"):
        return
    retour = (await session.execute(select(Feedback).where(
        Feedback.match_id == match_id, Feedback.member_id == membre_id).with_for_update())
    ).scalar_one_or_none()
    if retour is not None and retour.answered_at is not None:
        return                                  # la réponse du lien prime
    if retour is None:
        # Pas de lien à envoyer : un jeton que personne ne connaît, déjà échu.
        retour = Feedback(id=uuid.uuid4(), match_id=match_id, member_id=membre_id,
                          token_hash=retours.empreinte(secrets.token_urlsafe(32)),
                          expires_at=maintenant())
        session.add(retour)
    note = rencontre.get("note")
    retours.enregistrer(retour, eu_lieu=eu_lieu == "oui",
                        note=note if isinstance(note, int) and note > 0 else None,
                        commentaire=str(rencontre.get("commentaire") or ""))
    retour.source = "appel"
