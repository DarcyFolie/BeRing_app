"""
La configuration, en UN seul endroit.

Bhoa avait deux modules de configuration (`backend/app/core/config.py` et
`config/settings.py`) qui lisaient les mêmes variables chacun à sa façon ; on a
fini par ne plus savoir lequel gagnait. Ici, toute variable d'environnement est
un champ de `Settings`, et rien d'autre ne lit `os.environ`.

Ce module ne JUGE pas la configuration : la cohérence (clé de chiffrement en
production, résidence dans l'UE, WhatsApp complet ou absent) est vérifiée au
démarrage par `core/environnement.py`, qui refuse de lancer ce qui est faux.
"""
from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["dev", "test", "staging", "prod"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # ── Le déploiement ────────────────────────────────────────────────────
    app_env: Environment = "dev"
    # L'adresse publique de l'API : liens envoyés aux membres, webhook déclaré
    # chez Meta. En HTTPS hors du dev.
    public_url: str = "http://localhost:8010"
    log_level: str = "INFO"

    # ── La base ───────────────────────────────────────────────────────────
    database_url: str = "postgresql+asyncpg://bering:bering@localhost:5436/bering"
    test_database_url: str = "postgresql+asyncpg://bering:bering@localhost:5436/bering_test"

    # ── Le chiffrement au repos (Fernet) ──────────────────────────────────
    # `encryption_key` chiffre ; `encryption_previous_keys` (CSV) ne sert qu'à
    # relire ce qui a été écrit avant une rotation (cf. core/chiffrement.py).
    encryption_key: SecretStr | None = None
    encryption_previous_keys: SecretStr | None = None

    # ── La résidence des données ──────────────────────────────────────────
    # Aucune donnée de membre ne part hors de l'UE. `None` = la valeur par
    # défaut de l'environnement : stricte en staging et en production.
    eu_strict: bool | None = None

    # ── L'équipe ──────────────────────────────────────────────────────────
    # Les numéros des admins (CSV, format libre : normalisés au démarrage).
    admin_phones: str = ""

    # ── Google : Gemini, et Claude quand il passe par Vertex ──────────────
    google_cloud_project: str = ""
    # Vertex est la SEULE voie qui tient une région : l'API Developer (clé
    # d'API) n'en a pas, et n'est donc permise que hors mode strict.
    google_genai_use_vertexai: bool = True
    google_api_key: SecretStr | None = None
    gemini_location: str = "eu"
    gemini_fast_model: str = "gemini-3.8-flash"
    # Le secours quand le principal est saturé ou absent de la région.
    gemini_fallback_model: str = "gemini-3.5-flash"

    # ── Claude ────────────────────────────────────────────────────────────
    # `vertex` : Claude sur Google Cloud, en région UE (seule voie conforme au
    # mode strict). `anthropic` : l'API d'Anthropic, dont le traitement n'a pas
    # de garantie UE (`inference_geo` ne connaît que « us » et « global »).
    claude_backend: Literal["vertex", "anthropic"] = "vertex"
    claude_model: str = "claude-opus-5-5"
    claude_vertex_region: str = "eu"
    anthropic_api_key: SecretStr | None = None

    # ── Mistral (le chemin européen de rechange) ──────────────────────────
    mistral_api_key: SecretStr | None = None
    mistral_api_url: str = "https://api.mistral.ai/v1"
    # Épinglé : `mistral-medium-latest` a désigné un jour un modèle hors ZDR.
    mistral_model: str = "mistral-large-2512"

    # ── Qui fait quoi ─────────────────────────────────────────────────────
    # « fournisseur » ou « fournisseur:modèle ». `writer` rédige ce que les
    # membres lisent ; `fast` classe, extrait, résume.
    llm_role_writer: str = "claude"
    llm_role_fast: str = "gemini"

    # ── WhatsApp (Cloud API de Meta) ──────────────────────────────────────
    # Les quatre premiers vont ensemble : un webhook sans secret ne peut pas
    # vérifier ce qu'il reçoit.
    whatsapp_access_token: SecretStr | None = None
    whatsapp_phone_number_id: str = ""
    whatsapp_app_secret: SecretStr | None = None
    whatsapp_verify_token: SecretStr | None = None
    whatsapp_business_number: str = ""
    whatsapp_graph_url: str = "https://graph.facebook.com"
    whatsapp_graph_version: str = "v26.0"
    # Le faux Meta local (dev et tests seulement, refusé ailleurs au démarrage).
    whatsapp_simulator: bool = False
    # Où le simulateur poste les notifications qu'il fabrique : le webhook de
    # CE processus.
    whatsapp_simulator_webhook_url: str = "http://127.0.0.1:8000/whatsapp/webhook"

    # ── Propriétés dérivées ───────────────────────────────────────────────

    @property
    def is_production_like(self) -> bool:
        return self.app_env in ("staging", "prod")

    @property
    def eu_strict_effective(self) -> bool:
        if self.eu_strict is not None:
            return self.eu_strict
        return self.is_production_like

    @property
    def whatsapp_configured(self) -> bool:
        return all((
            secret(self.whatsapp_access_token),
            self.whatsapp_phone_number_id,
            secret(self.whatsapp_app_secret),
            secret(self.whatsapp_verify_token),
        ))

    @property
    def whatsapp_partially_configured(self) -> bool:
        champs = (
            secret(self.whatsapp_access_token),
            self.whatsapp_phone_number_id,
            secret(self.whatsapp_app_secret),
            secret(self.whatsapp_verify_token),
        )
        return any(champs) and not all(champs)


def secret(valeur: SecretStr | None) -> str:
    """La valeur d'un secret, ou « » s'il est absent ou vide."""
    return valeur.get_secret_value().strip() if valeur else ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
