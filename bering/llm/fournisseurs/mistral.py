"""
Mistral, le chemin européen de rechange (API hébergée dans l'UE).

Pas branché sur un rôle par défaut : il suffit de poser
`LLM_ROLE_WRITER=mistral` (ou `mistral:<modèle>`) et `MISTRAL_API_KEY`.

Repris de Bhoa : le modèle est ÉPINGLÉ (`mistral-large-2512`) — un alias
`-latest` a déjà désigné un modèle hors du périmètre ZDR du compte ; et le
compte est limité (15 requêtes/min au départ), donc on recule sur un 429.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx

from bering.config import Settings, secret
from bering.llm.types import LLMRequest, LLMResult, Usage

logger = logging.getLogger(__name__)

ATTENTES = (2.0, 6.0)


class Mistral:
    nom = "mistral"

    def __init__(self, client: httpx.AsyncClient, modele_par_defaut: str):
        self.client = client
        self.modele_par_defaut = modele_par_defaut

    @classmethod
    def depuis(cls, settings: Settings) -> Mistral | None:
        cle = secret(settings.mistral_api_key)
        if not cle:
            return None
        client = httpx.AsyncClient(
            base_url=settings.mistral_api_url.rstrip("/"),
            headers={"Authorization": f"Bearer {cle}"},
            timeout=httpx.Timeout(120.0, connect=10.0),
        )
        return cls(client, settings.mistral_model)

    async def complete(self, modele: str, demande: LLMRequest) -> LLMResult:
        corps: dict[str, Any] = {
            "model": modele,
            "max_tokens": demande.max_output_tokens,
            "messages": [{"role": "system", "content": demande.system}]
                        + [{"role": m.role, "content": m.content} for m in demande.messages],
        }
        if demande.json_schema:
            corps["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "sortie", "schema": demande.json_schema, "strict": True},
            }

        for essai in range(len(ATTENTES) + 1):
            try:
                rep = await self.client.post("/chat/completions", json=corps)
            except httpx.TimeoutException:
                return LLMResult.echec(self.nom, modele, "delai")
            except httpx.HTTPError:
                return LLMResult.echec(self.nom, modele, "reseau")
            if rep.status_code == 429 or rep.status_code >= 500:
                if essai < len(ATTENTES):
                    await asyncio.sleep(ATTENTES[essai])
                    continue
                return LLMResult.echec(self.nom, modele,
                                       "quota" if rep.status_code == 429 else "panne")
            if rep.status_code in (401, 403):
                return LLMResult.echec(self.nom, modele, "acces")
            if rep.status_code >= 400:
                return LLMResult.echec(self.nom, modele, "requete")
            break

        donnees = rep.json()
        u = donnees.get("usage") or {}
        usage = Usage(input_tokens=u.get("prompt_tokens", 0) or 0,
                      output_tokens=u.get("completion_tokens", 0) or 0)
        choix = (donnees.get("choices") or [{}])[0]
        if choix.get("finish_reason") == "length":
            return LLMResult.echec(self.nom, modele, "tronque", usage)
        texte = ((choix.get("message") or {}).get("content") or "").strip()
        if not texte:
            return LLMResult.echec(self.nom, modele, "vide", usage)
        return LLMResult(ok=True, provider=self.nom, model=modele, text=texte, usage=usage)

    async def fermer(self) -> None:
        await self.client.aclose()
