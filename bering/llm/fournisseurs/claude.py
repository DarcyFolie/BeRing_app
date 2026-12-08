"""
Claude (Anthropic), par Vertex AI en région UE ou par l'API d'Anthropic.

- **Vertex** (`CLAUDE_BACKEND=vertex`) : la seule voie qui tienne une région
  européenne, donc la seule admise en mode strict. Authentification par le
  compte de service Google (GOOGLE_APPLICATION_CREDENTIALS), pas de clé.
- **API d'Anthropic** (`CLAUDE_BACKEND=anthropic`) : pas de garantie UE
  (`inference_geo` ne connaît que « us » et « global ») ; permise hors mode
  strict seulement (cf. core/residence.py). On y active le repli côté serveur
  en cas de refus (`fallbacks="default"`), absent de Vertex.

Claude Opus 5.5 réfléchit toujours (réflexion adaptative) : on ne règle que
l'effort, dont le défaut est « medium ». Pour un message WhatsApp de quelques
lignes, l'appelant demande « low ».
"""
from __future__ import annotations

import logging
from typing import Any

import anthropic

from bering.config import Settings, secret
from bering.llm.types import LLMRequest, LLMResult, Usage

logger = logging.getLogger(__name__)

BETA_REPLI_SERVEUR = "server-side-fallback-2026-07-01"


class Claude:
    nom = "claude"

    def __init__(self, client: Any, modele_par_defaut: str, repli_serveur: bool):
        self.client = client
        self.modele_par_defaut = modele_par_defaut
        self.repli_serveur = repli_serveur

    @classmethod
    def depuis(cls, settings: Settings) -> Claude | None:
        if settings.claude_backend == "vertex":
            if not settings.google_cloud_project:
                return None
            client = anthropic.AsyncAnthropicVertex(
                project_id=settings.google_cloud_project,
                region=settings.claude_vertex_region,
                timeout=120.0,
            )
            return cls(client, settings.claude_model, repli_serveur=False)
        cle = secret(settings.anthropic_api_key)
        if not cle:
            return None
        return cls(anthropic.AsyncAnthropic(api_key=cle, timeout=120.0),
                   settings.claude_model, repli_serveur=True)

    async def complete(self, modele: str, demande: LLMRequest) -> LLMResult:
        params: dict[str, Any] = {
            "model": modele,
            "max_tokens": demande.max_output_tokens,
            "system": demande.system,
            "messages": [{"role": m.role, "content": m.content} for m in demande.messages],
            # Cache automatique du préfixe stable (consigne système, historique).
            # Sous le seuil minimal du modèle, il ne cache rien, sans erreur.
            "cache_control": {"type": "ephemeral"},
        }
        sortie: dict[str, Any] = {}
        if demande.effort:
            sortie["effort"] = demande.effort
        if demande.json_schema:
            sortie["format"] = {"type": "json_schema", "schema": demande.json_schema}
        if sortie:
            params["output_config"] = sortie

        try:
            if self.repli_serveur:
                reponse = await self.client.beta.messages.create(
                    **params, betas=[BETA_REPLI_SERVEUR], fallbacks="default")
            else:
                reponse = await self.client.messages.create(**params)
        except anthropic.RateLimitError:
            return LLMResult.echec(self.nom, modele, "quota")
        except anthropic.APITimeoutError:
            return LLMResult.echec(self.nom, modele, "delai")
        except anthropic.APIConnectionError:
            return LLMResult.echec(self.nom, modele, "reseau")
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError):
            return LLMResult.echec(self.nom, modele, "acces")
        except anthropic.NotFoundError:
            return LLMResult.echec(self.nom, modele, "modele_introuvable")
        except anthropic.BadRequestError as exc:
            logger.error("[Claude] Requête refusée (%s) : %s", modele, exc.message)
            return LLMResult.echec(self.nom, modele, "requete")
        except anthropic.APIStatusError as exc:
            return LLMResult.echec(self.nom, modele, "panne" if exc.status_code >= 500 else "api")

        u = reponse.usage
        usage = Usage(
            input_tokens=u.input_tokens or 0,
            output_tokens=u.output_tokens or 0,
            cached_input_tokens=getattr(u, "cache_read_input_tokens", 0) or 0,
            cache_write_tokens=getattr(u, "cache_creation_input_tokens", 0) or 0,
        )
        # Le modèle qui a réellement répondu (un repli peut en avoir servi un autre).
        servi = getattr(reponse, "model", None) or modele
        if reponse.stop_reason == "refusal":
            return LLMResult.echec(self.nom, servi, "refus", usage)
        if reponse.stop_reason == "max_tokens":
            # Un message coupé au milieu d'une phrase ne part pas chez un membre.
            return LLMResult.echec(self.nom, servi, "tronque", usage)
        texte = "".join(b.text for b in reponse.content if b.type == "text").strip()
        if not texte:
            return LLMResult.echec(self.nom, servi, "vide", usage)
        return LLMResult(ok=True, provider=self.nom, model=servi, text=texte, usage=usage)

    async def fermer(self) -> None:
        await self.client.close()
