"""
Gemini (Google), par Vertex AI en région UE — ou, hors mode strict, par l'API
Developer (clé d'API, sans région).

Repris de Bhoa, ce qui a été appris à la dure :
- un modèle Gemini a SA région, et le plus récent n'est pas servi partout : le
  principal (`gemini-3.8-flash`) vit au point `eu` ;
- quand le principal sature (429), est en panne (5xx) ou n'existe pas dans la
  région (404), on bascule UNE fois sur le secours (`gemini-3.5-flash`). Jamais
  vers un autre fournisseur : la promesse faite sur les données change avec lui ;
- `prompt_token_count` INCLUT les jetons servis par le cache, et la réflexion
  est comptée à part mais facturée en sortie : les deux se corrigent ici.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx
from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from bering.config import Settings, secret
from bering.llm.types import EmbedRequest, EmbedResult, LLMRequest, LLMResult, Usage

logger = logging.getLogger(__name__)

# Ce qui justifie le secours : saturation, panne, modèle absent de la région.
CODES_SECOURS = {404, 429, 500, 502, 503, 504}
FINS_REFUS = {"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION"}


# Au-delà, le principal est engorgé : 70 s sans réponse le 2026-12-22, quand le secours
# répondait en 3 s. Un tour ordinaire prend 4 s.
PATIENCE_S = 12.0


class Gemini:
    nom = "gemini"
    patience = PATIENCE_S

    def __init__(self, client: Any, modele_par_defaut: str, secours: str | None,
                 client_vecteurs: Any = None):
        self.client = client
        # Les vecteurs ont leur propre région sur Vertex (voir GEMINI_EMBED_LOCATION).
        self.client_vecteurs = client_vecteurs or client
        self.modele_par_defaut = modele_par_defaut
        self.secours = secours

    @classmethod
    def depuis(cls, settings: Settings) -> Gemini | None:
        options = types.HttpOptions(timeout=120_000)   # en millisecondes
        if settings.google_genai_use_vertexai:
            if not settings.google_cloud_project:
                return None
            client = genai.Client(vertexai=True, project=settings.google_cloud_project,
                                  location=settings.gemini_location, http_options=options)
            vecteurs = None
            if settings.gemini_embed_location != settings.gemini_location:
                vecteurs = genai.Client(vertexai=True, project=settings.google_cloud_project,
                                        location=settings.gemini_embed_location,
                                        http_options=options)
        else:
            cle = secret(settings.google_api_key)
            if not cle:
                return None
            client = genai.Client(api_key=cle, http_options=options)
            vecteurs = None
        return cls(client, settings.gemini_fast_model, settings.gemini_fallback_model or None,
                   vecteurs)

    async def complete(self, modele: str, demande: LLMRequest) -> LLMResult:
        """
        Le principal ; le secours s'il échoue, ou, s'il TARDE, en parallèle :
        la première bonne réponse gagne, l'autre appel est abandonné.
        """
        if not self.secours or self.secours == modele:
            return (await self._appel(modele, demande))[0]
        principal = asyncio.create_task(self._appel(modele, demande))
        appels = {principal}
        try:
            await asyncio.wait(appels, timeout=self.patience)
            if principal.done():
                resultat, code = principal.result()
                if code not in CODES_SECOURS:
                    return resultat
                logger.warning("[Gemini] %s indisponible (%s) : bascule sur %s.", modele, code,
                               self.secours)
                return (await self._appel(self.secours, demande))[0]
            logger.warning("[Gemini] %s tarde (%s s) : %s part aussi.", modele, self.patience,
                           self.secours)
            appels.add(asyncio.create_task(self._appel(self.secours, demande)))
            en_attente = set(appels)
            resultat = None
            while en_attente:
                finis, en_attente = await asyncio.wait(en_attente,
                                                       return_when=asyncio.FIRST_COMPLETED)
                for tache in finis:
                    resultat = tache.result()[0]
                    if resultat.ok:
                        return resultat
            assert resultat is not None
            return resultat
        finally:
            for tache in appels:
                tache.cancel()

    async def _appel(self, modele: str, demande: LLMRequest) -> tuple[LLMResult, int | None]:
        contenus = [
            types.Content(role="user" if m.role == "user" else "model",
                          parts=[types.Part.from_text(text=m.content)])
            for m in demande.messages
        ]
        config = types.GenerateContentConfig(
            system_instruction=demande.system,
            max_output_tokens=demande.max_output_tokens,
        )
        if demande.json_schema:
            config.response_mime_type = "application/json"
            config.response_json_schema = demande.json_schema
        try:
            reponse = await self.client.aio.models.generate_content(
                model=modele, contents=contenus, config=config)
        except genai_errors.APIError as exc:
            code = getattr(exc, "code", None)
            genre = {429: "quota", 404: "modele_introuvable", 401: "acces", 403: "acces",
                     400: "requete"}.get(code, "panne" if (code or 0) >= 500 else "api")
            return LLMResult.echec(self.nom, modele, genre), code
        except (httpx.TimeoutException, TimeoutError):
            return LLMResult.echec(self.nom, modele, "delai"), 503
        except httpx.HTTPError:
            return LLMResult.echec(self.nom, modele, "reseau"), 503

        usage = _usage(reponse)
        fin = _fin(reponse)
        if fin in FINS_REFUS:
            return LLMResult.echec(self.nom, modele, "refus", usage), None
        if fin == "MAX_TOKENS":
            return LLMResult.echec(self.nom, modele, "tronque", usage), None
        texte = (reponse.text or "").strip()
        if not texte:
            return LLMResult.echec(self.nom, modele, "vide", usage), None
        return LLMResult(ok=True, provider=self.nom, model=modele, text=texte, usage=usage), None

    async def embed(self, modele: str, demande: EmbedRequest) -> EmbedResult:
        """
        Un appel par texte : sur Vertex, `gemini-embedding-001` n'accepte qu'un
        texte par requête. Les appels partent ensemble.
        """
        config = types.EmbedContentConfig(task_type=demande.task,
                                          output_dimensionality=demande.dimensions)
        try:
            reponses = await asyncio.gather(*(
                self.client_vecteurs.aio.models.embed_content(model=modele, contents=texte, config=config)
                for texte in demande.texts))
        except genai_errors.APIError as exc:
            code = getattr(exc, "code", None)
            genre = {429: "quota", 404: "modele_introuvable", 401: "acces", 403: "acces",
                     400: "requete"}.get(code, "panne" if (code or 0) >= 500 else "api")
            return EmbedResult.echec(self.nom, modele, genre)
        except (httpx.TimeoutException, TimeoutError):
            return EmbedResult.echec(self.nom, modele, "delai")
        except httpx.HTTPError:
            return EmbedResult.echec(self.nom, modele, "reseau")
        vecteurs: list[list[float]] = []
        jetons = 0
        for reponse in reponses:
            [plongement] = reponse.embeddings or [None]
            if plongement is None or not plongement.values:
                return EmbedResult.echec(self.nom, modele, "vide")
            vecteurs.append(list(plongement.values))
            stats = getattr(plongement, "statistics", None)
            jetons += int(getattr(stats, "token_count", 0) or 0)
        return EmbedResult(ok=True, provider=self.nom, model=modele, vectors=vecteurs,
                           usage=Usage(input_tokens=jetons))

    async def fermer(self) -> None:
        clients = [self.client] + ([self.client_vecteurs]
                                   if self.client_vecteurs is not self.client else [])
        for client in clients:
            aclose = getattr(client.aio, "aclose", None)
            if aclose is not None:
                await aclose()


def _usage(reponse: Any) -> Usage:
    meta = getattr(reponse, "usage_metadata", None)
    if meta is None:
        return Usage()
    total = meta.prompt_token_count or 0
    cache = meta.cached_content_token_count or 0
    reflexion = meta.thoughts_token_count or 0
    return Usage(input_tokens=max(total - cache, 0), cached_input_tokens=cache,
                 output_tokens=(meta.candidates_token_count or 0) + reflexion)


def _fin(reponse: Any) -> str | None:
    candidats = getattr(reponse, "candidates", None) or []
    if not candidats or candidats[0].finish_reason is None:
        return None
    fin = candidats[0].finish_reason
    return getattr(fin, "name", str(fin))
