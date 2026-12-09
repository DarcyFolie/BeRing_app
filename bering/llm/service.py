"""
La SEULE porte vers les modèles : `LLMService.complete(role, demande)`.

Elle fait trois choses que chaque appelant oublierait autrement :
1. choisir le fournisseur et le modèle du RÔLE (configuration, pas code) ;
2. lire la sortie (JSON au premier objet clos, bornes de quarantaine retirées) ;
3. COMPTER l'appel, réussi ou non (`llm_calls`). Tout appel est compté.

Un rôle dont le fournisseur n'est pas configuré rend un échec
« non_configure » : le code appelant a un repli (texte fixe), pas une panne.

Jamais de bascule d'un fournisseur à l'autre : chacun porte sa propre
promesse sur les données (région, conservation). Le secours, quand il existe,
est un autre modèle du MÊME fournisseur (Gemini).
"""
from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bering.config import Settings
from bering.db.models import LlmCall
from bering.llm import tarifs
from bering.llm.fournisseurs import Fournisseur
from bering.llm.fournisseurs.claude import Claude
from bering.llm.fournisseurs.gemini import Gemini
from bering.llm.fournisseurs.gemini_live import GeminiLive
from bering.llm.fournisseurs.mistral import Mistral
from bering.llm.quarantaine import nettoyer_sortie, nettoyer_structure
from bering.llm.sortie_json import premier_objet
from bering.llm.types import (
    EmbedRequest,
    EmbedResult,
    LLMRequest,
    LLMResult,
    Role,
    Usage,
    VoixDemande,
    VoixIndisponible,
)

logger = logging.getLogger(__name__)

CONSTRUCTEURS = {"claude": Claude, "gemini": Gemini, "mistral": Mistral}


def construire_fournisseurs(settings: Settings) -> dict[str, Fournisseur]:
    """Les fournisseurs CONFIGURÉS (clé ou projet présents), et eux seuls."""
    fournisseurs: dict[str, Fournisseur] = {}
    for nom, classe in CONSTRUCTEURS.items():
        instance = classe.depuis(settings)
        if instance is not None:
            fournisseurs[nom] = instance
    return fournisseurs


def construire_voix(settings: Settings) -> GeminiLive | None:
    """La voix des appels (Gemini Live, région de l'UE), si Vertex est configuré."""
    return GeminiLive.depuis(settings)


ROLE_VOIX = "voix"


def _route(valeur: str) -> tuple[str, str | None]:
    """« claude » → (claude, None) ; « gemini:gemini-3.5-flash » → (gemini, …)."""
    fournisseur, _, modele = valeur.partition(":")
    return fournisseur.strip().lower(), (modele.strip() or None)


class LLMService:
    def __init__(self, settings: Settings, sessions: async_sessionmaker[AsyncSession] | None,
                 fournisseurs: dict[str, Fournisseur], voix: Any | None = None):
        self._sessions = sessions
        self._fournisseurs = fournisseurs
        # La voix a son propre fournisseur : une autre région, un autre protocole.
        self._voix = voix
        self._routes = {
            Role.WRITER: _route(settings.llm_role_writer),
            Role.FAST: _route(settings.llm_role_fast),
            Role.EMBED: _route(settings.llm_role_embed),
        }
        for role, (nom, _) in self._routes.items():
            if nom not in CONSTRUCTEURS:
                raise ValueError(f"Rôle {role} : fournisseur inconnu « {nom} ».")

    def route(self, role: Role) -> tuple[str, str]:
        nom, modele = self._routes[role]
        fournisseur = self._fournisseurs.get(nom)
        defaut = fournisseur.modele_par_defaut if fournisseur else "?"
        return nom, modele or defaut

    def disponible(self, role: Role) -> bool:
        return self._routes[role][0] in self._fournisseurs

    def etat(self) -> dict[str, str]:
        """Pour /health : qui sert quel rôle, ou « non configuré »."""
        return {role.value: (f"{n}:{m}" if self.disponible(role) else f"{n} (non configuré)")
                for role in Role for n, m in [self.route(role)]}

    async def complete(self, role: Role, demande: LLMRequest) -> LLMResult:
        nom, modele = self.route(role)
        fournisseur = self._fournisseurs.get(nom)
        debut = time.monotonic()
        if fournisseur is None:
            resultat = LLMResult.echec(nom, modele, "non_configure")
        else:
            try:
                resultat = await fournisseur.complete(modele, demande)
            except Exception:  # un bug chez nous ou dans un SDK : compté, jamais propagé
                logger.exception("[LLM] Erreur inattendue (%s:%s, %s).", nom, modele, demande.purpose)
                resultat = LLMResult.echec(nom, modele, "inattendue")
        resultat.latency_ms = int((time.monotonic() - debut) * 1000)

        if resultat.ok:
            if demande.json_schema is not None:
                donnees = premier_objet(resultat.text)
                if donnees is None:
                    resultat.ok, resultat.error_kind = False, "json"
                else:
                    resultat.data = nettoyer_structure(donnees)
            else:
                resultat.text = nettoyer_sortie(resultat.text)
        if not resultat.ok:
            resultat.text = ""
            logger.warning("[LLM] Échec %s (%s:%s, %s, %d ms).", resultat.error_kind,
                           resultat.provider, resultat.model, demande.purpose, resultat.latency_ms)

        await self._compter(role, demande, resultat)
        return resultat

    @property
    def voix_disponible(self) -> bool:
        return self._voix is not None

    @asynccontextmanager
    async def voix(self, demande: VoixDemande) -> AsyncIterator[Any]:
        """
        Une ligne vocale (une partie d'appel), comptée à sa fermeture dans
        `llm_calls` (rôle `voix`, durée en latence). Lève `VoixIndisponible`
        si elle ne s'ouvre pas — l'appelant le dit au membre.
        """
        fournisseur = self._voix
        modele = getattr(fournisseur, "modele", "?")
        debut = time.monotonic()
        if fournisseur is None:
            await self._compter_voix(demande, modele, Usage(), "non_configure", 0)
            raise VoixIndisponible("non_configure")
        try:
            async with fournisseur.ouvrir(demande) as ligne:
                try:
                    yield ligne
                finally:
                    duree = int((time.monotonic() - debut) * 1000)
                    await self._compter_voix(demande, modele, ligne.usage,
                                             "coupee" if ligne.coupee else None, duree)
        except VoixIndisponible as exc:
            await self._compter_voix(demande, modele, Usage(), exc.genre,
                                     int((time.monotonic() - debut) * 1000))
            raise

    async def _compter_voix(self, demande: VoixDemande, modele: str, u: Usage,
                            erreur: str | None, duree_ms: int) -> None:
        if self._sessions is None:
            return
        ligne = LlmCall(
            provider="gemini", model=modele[:64], role=ROLE_VOIX, purpose=demande.purpose,
            member_id=demande.member_id, ok=erreur is None, error_kind=erreur,
            input_tokens=u.input_tokens, output_tokens=u.output_tokens,
            cached_input_tokens=0, cache_write_tokens=0, latency_ms=duree_ms,
            # Le tarif de la voix n'est pas relevé ici : inconnu plutôt que deviné.
            cost_usd_micro=tarifs.cout_usd_micro(modele, u.input_tokens, u.output_tokens, 0),
        )
        try:
            async with self._sessions() as session:
                session.add(ligne)
                await session.commit()
        except Exception:
            logger.exception("[LLM] Ligne vocale NON comptée (%s).", demande.purpose)

    async def embed(self, demande: EmbedRequest) -> EmbedResult:
        """Des vecteurs, par le rôle `embed`. Compté comme tout appel."""
        nom, modele = self.route(Role.EMBED)
        fournisseur = self._fournisseurs.get(nom)
        debut = time.monotonic()
        if fournisseur is None:
            resultat = EmbedResult.echec(nom, modele, "non_configure")
        elif not hasattr(fournisseur, "embed"):
            resultat = EmbedResult.echec(nom, modele, "non_supporte")
        else:
            try:
                resultat = await fournisseur.embed(modele, demande)
            except Exception:
                logger.exception("[LLM] Erreur inattendue (vecteurs %s:%s, %s).",
                                 nom, modele, demande.purpose)
                resultat = EmbedResult.echec(nom, modele, "inattendue")
        if resultat.ok and len(resultat.vectors) != len(demande.texts):
            resultat = EmbedResult.echec(nom, modele, "incomplet")
        if resultat.ok and any(len(v) != demande.dimensions for v in resultat.vectors):
            resultat = EmbedResult.echec(nom, modele, "dimension")
        resultat.latency_ms = int((time.monotonic() - debut) * 1000)
        if not resultat.ok:
            logger.warning("[LLM] Échec %s (vecteurs %s:%s, %s).", resultat.error_kind,
                           nom, modele, demande.purpose)
        await self._compter(Role.EMBED, demande, resultat)
        return resultat

    async def _compter(self, role: Role, demande: LLMRequest | EmbedRequest,
                       r: LLMResult | EmbedResult) -> None:
        if self._sessions is None:
            return
        u = r.usage
        ligne = LlmCall(
            provider=r.provider, model=r.model, role=role.value, purpose=demande.purpose,
            member_id=demande.member_id, ok=r.ok, error_kind=r.error_kind,
            input_tokens=u.input_tokens, output_tokens=u.output_tokens,
            cached_input_tokens=u.cached_input_tokens, cache_write_tokens=u.cache_write_tokens,
            latency_ms=r.latency_ms,
            cost_usd_micro=tarifs.cout_usd_micro(r.model, u.input_tokens, u.output_tokens,
                                                 u.cached_input_tokens, u.cache_write_tokens),
        )
        try:
            async with self._sessions() as session:
                session.add(ligne)
                await session.commit()
        except Exception:
            # L'appel a eu lieu ; ne pas pouvoir l'écrire ne doit pas perdre la
            # réponse du membre. Mais ça se voit.
            logger.exception("[LLM] Appel NON compté (%s:%s, %s).", r.provider, r.model,
                             demande.purpose)

    async def fermer(self) -> None:
        for fournisseur in [*self._fournisseurs.values(), *([self._voix] if self._voix else [])]:
            try:
                await fournisseur.fermer()
            except Exception:  # noqa: S110 — fermeture au mieux, à l'arrêt
                pass
