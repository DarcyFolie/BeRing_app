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

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bering.config import Settings
from bering.db.models import LlmCall
from bering.llm import tarifs
from bering.llm.fournisseurs import Fournisseur
from bering.llm.fournisseurs.claude import Claude
from bering.llm.fournisseurs.gemini import Gemini
from bering.llm.fournisseurs.mistral import Mistral
from bering.llm.quarantaine import nettoyer_sortie, nettoyer_structure
from bering.llm.sortie_json import premier_objet
from bering.llm.types import EmbedRequest, EmbedResult, LLMRequest, LLMResult, Role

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


def _route(valeur: str) -> tuple[str, str | None]:
    """« claude » → (claude, None) ; « gemini:gemini-3.5-flash » → (gemini, …)."""
    fournisseur, _, modele = valeur.partition(":")
    return fournisseur.strip().lower(), (modele.strip() or None)


class LLMService:
    def __init__(self, settings: Settings, sessions: async_sessionmaker[AsyncSession] | None,
                 fournisseurs: dict[str, Fournisseur]):
        self._sessions = sessions
        self._fournisseurs = fournisseurs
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
        for fournisseur in self._fournisseurs.values():
            try:
                await fournisseur.fermer()
            except Exception:  # noqa: S110 — fermeture au mieux, à l'arrêt
                pass
