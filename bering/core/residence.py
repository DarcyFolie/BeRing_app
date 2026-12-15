"""
Où partent les données des membres — et la garantie qu'elles restent dans l'UE.

Dans Bhoa, cette garde est arrivée tard (audit du 17 octobre 2026) : le texte
passait par Vertex en `global`, la voix par une API sans région, un secours
américain était allumé. Ici elle existe dès la première ligne : en mode strict
(défaut en staging et en production), une configuration qui ferait sortir une
donnée de l'UE EMPÊCHE le démarrage. Une promesse faite aux membres se tient
par le code, pas par un `.env` qu'on relit de temps en temps.

Ce que la garde couvre : les modèles d'IA, les seuls tiers à qui l'on envoie le
contenu des conversations de notre propre initiative.

Ce qu'elle ne couvre pas, et c'est dit dans docs/ARCHITECTURE.md : WhatsApp
lui-même. Le canal est celui de Meta, que le membre a choisi ; la Cloud API
traite les messages dans ses centres de données. C'est la nature du canal, pas
une sortie qu'on décide.
"""
from __future__ import annotations

import logging

from bering.config import Settings

logger = logging.getLogger(__name__)

# Les régions Google Cloud situées dans l'Union européenne. `eu` est le point
# d'accès multirégional (traitement garanti dans l'UE). Ni `global`, ni
# `europe-west2` (Londres), ni `europe-west6` (Zurich) : hors UE.
REGIONS_UE = frozenset({
    "eu",
    "europe-west1",       # Belgique
    "europe-west3",       # Allemagne
    "europe-west4",       # Pays-Bas
    "europe-west8",       # Italie
    "europe-west9",       # France
    "europe-west10",      # Allemagne
    "europe-west12",      # Italie
    "europe-southwest1",  # Espagne
    "europe-north1",      # Finlande
    "europe-central2",    # Pologne
})

MISTRAL_UE = "https://api.mistral.ai/"


def fournisseurs_utilises(settings: Settings) -> set[str]:
    """Les fournisseurs qu'au moins un rôle désigne."""
    return {role.split(":", 1)[0].strip().lower()
            for role in (settings.llm_role_writer, settings.llm_role_fast,
                         settings.llm_role_embed) if role}


def ecarts(settings: Settings) -> list[str]:
    """Ce qui, dans la configuration, ferait traiter une donnée hors de l'UE."""
    problemes: list[str] = []
    utilises = fournisseurs_utilises(settings)

    if "gemini" in utilises:
        if not settings.google_genai_use_vertexai:
            problemes.append(
                "Gemini passe par l'API Developer (GOOGLE_GENAI_USE_VERTEXAI=false) : "
                "elle n'a pas de région.")
        elif settings.gemini_location not in REGIONS_UE:
            problemes.append(f"GEMINI_LOCATION={settings.gemini_location} n'est pas une région de l'UE.")
        if (settings.google_genai_use_vertexai
                and settings.gemini_embed_location not in REGIONS_UE):
            problemes.append(f"GEMINI_EMBED_LOCATION={settings.gemini_embed_location} "
                             "n'est pas une région de l'UE.")

    if "claude" in utilises:
        if settings.claude_backend != "vertex":
            problemes.append(
                "Claude passe par l'API d'Anthropic (CLAUDE_BACKEND=anthropic) : son "
                "traitement n'est garanti ni dans l'UE ni ailleurs (« us » ou « global »).")
        elif settings.claude_vertex_region not in REGIONS_UE:
            problemes.append(
                f"CLAUDE_VERTEX_REGION={settings.claude_vertex_region} n'est pas une région de l'UE.")

    # La voix des appels : Gemini Live, dès qu'un projet Google est configuré.
    if settings.google_cloud_project and settings.live_location not in REGIONS_UE - {"eu"}:
        problemes.append(f"LIVE_LOCATION={settings.live_location} n'est pas une région de "
                         "l'UE qui sert la voix (une région précise : « eu » ne la sert pas).")

    if "mistral" in utilises and not settings.mistral_api_url.startswith(MISTRAL_UE):
        problemes.append(f"MISTRAL_API_URL={settings.mistral_api_url} n'est pas l'API européenne de Mistral.")

    return problemes


def verifier_au_demarrage(settings: Settings) -> None:
    problemes = ecarts(settings)
    if not settings.eu_strict_effective:
        if problemes:
            logger.warning("[résidence] Mode strict ÉTEINT, et des données partiraient hors "
                           "de l'UE : %s", " ; ".join(problemes))
        return
    if problemes:
        raise RuntimeError(
            "Traitement dans l'UE exigé (mode strict), mais :\n"
            + "\n".join(f"  · {p}" for p in problemes)
            + "\nCorriger la configuration, ou poser EU_STRICT=false hors production.")
    logger.info("[résidence] Traitement des données dans l'UE : configuration conforme.")
