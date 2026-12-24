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

from pydantic import SecretStr, field_validator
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

    @field_validator("eu_strict", mode="before")
    @classmethod
    def _eu_strict_vide(cls, v):
        # `EU_STRICT=` (vide, comme dans les fichiers d'exemple) = la valeur
        # par défaut de l'environnement, pas une erreur de lecture.
        return None if isinstance(v, str) and not v.strip() else v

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
    # Les vecteurs : `gemini-embedding-001` n'est servi que dans une région
    # PRÉCISE (« eu » répond 404), à l'inverse des modèles de texte.
    gemini_embed_location: str = "europe-west1"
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
    # membres lisent ; `fast` classe, extrait, résume. Tout passe par Gemini
    # (le crédit Google) : Claude reste branchable, mais il est facturé à part.
    llm_role_writer: str = "gemini"
    llm_role_fast: str = "gemini"
    # Les vecteurs du matching. Une autre dimension que 768 exige une migration.
    llm_role_embed: str = "gemini:gemini-embedding-001"

    # ── Le matching et le double opt-in (spécification § 4.4 à 4.7, § 6) ──
    # Candidats passés au classement par le modèle, après filtres et vecteurs.
    match_candidates: int = 12
    # Rareté : une sollicitation (proposition reçue en B) tous les N jours.
    cap_days: int = 3
    # Délais de réponse : A (il a demandé), B (relance à mi-chemin).
    answer_a_days: int = 7
    answer_b_hours: int = 72
    reminder_b_hours: int = 36
    # Le temps laissé à B pour dire pourquoi il refuse, avant de prévenir A.
    refusal_relay_hours: int = 12
    # Une demande sans bon profil reste ouverte ce temps-là.
    request_ttl_days: int = 42
    # Validation des propositions par l'équipe, avant B : la valeur de départ ;
    # « validation on/off » sur WhatsApp la change (table app_settings).
    admin_validation_default: bool = True
    # ── Phase 4 : retours, proactivité, plafonds (valeurs de départ, à confirmer) ──
    # Le retour est demandé N jours après la présentation (§ 4.6) ; son lien
    # vit ce temps-là.
    feedback_days: int = 7
    feedback_link_days: int = 30
    # Propositions proactives (§ 4.7) : un membre est revu au plus tous les N
    # jours, et seul un match très sûr part sans qu'il ait rien demandé.
    proactive_enabled: bool = True
    proactive_interval_days: int = 7
    # Le point de la semaine (§ 4.8) : des nouvelles demandées tous les N jours,
    # pas à qui nous a écrit depuis moins de `checkin_quiet_days` jours.
    checkin_enabled: bool = True
    checkin_interval_days: int = 7
    checkin_quiet_days: int = 3
    # La suggestion après des nouvelles ou un appel (§ 4.8) : une au plus tous les N jours.
    # Moins que le point de la semaine : il ne répond pas toujours le même jour.
    suggestion_enabled: bool = True
    suggestion_interval_days: int = 5
    # Les liens du répertoire externe, vérifiés chaque semaine ; l'équipe est prévenue.
    link_check_enabled: bool = True
    # Un expert est sollicité au plus N fois sur 30 jours (§ 9, § 12.5).
    expert_cap_30_days: int = 4
    # L'inscription par le site (§ 7.3) : les origines permises (CSV, CORS) et
    # le modèle Meta d'accueil (paramètre : le prénom). Sans modèle, le site
    # renvoie vers un lien wa.me : c'est le visiteur qui écrit le premier.
    site_origins: str = ""
    whatsapp_template_welcome: str = ""
    # Où écrire pour les actions définitives (suppression, § 4.9) ; la politique
    # de confidentialité, citée à l'accueil.
    contact_email: str = ""
    privacy_url: str = ""
    # Le mail à l'équipe à chaque demande d'invitation (`services/courriel`) :
    # les adresses (CSV) et le compte qui envoie. Avec Gmail, SMTP_PASSWORD est
    # un « mot de passe d'application ». STARTTLS toujours.
    team_emails: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: SecretStr | None = None

    # ── Phase 3 : les appels vocaux (salle du site, `/appel/<code>`) ──────
    # La voix passe par Gemini Live sur Vertex, dans une région PRÉCISE de
    # l'UE : la voix n'est pas servie par le point « eu ». Relevé de Bhoa
    # (17 oct. 2026) : seul ce modèle était servi en Europe, à Saint-Ghislain.
    live_location: str = "europe-west1"
    live_model: str = "gemini-live-2.5-flash-native-audio"
    live_voice: str = "Kore"
    # Le lien d'appel vit ce temps-là.
    call_link_days: int = 7
    # La durée de chaque partie, en secondes (accueil, nouvelles, questions) :
    # un appel COURT. Valeurs de départ, à régler après les premiers appels.
    call_parts_seconds: str = "120,300,180"
    # Au-delà, l'appel se termine quoi qu'il arrive (toutes connexions comprises).
    call_max_seconds: int = 900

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
    # Serveur d'essai : le compte de chaque testeur du portail (identifiant Nginx),
    # « identifiant:numéro:prénom », séparés par des virgules. À sa première
    # connexion, il est inscrit comme par le site et reçoit le modèle d'accueil.
    simulator_testers: str = ""
    # Le modèle de message (approuvé par Meta) qui rouvre la fenêtre de 24 h :
    # « BeRing a du nouveau pour vous ». Vide : les messages attendent que le
    # membre écrive (boîte aux lettres, services/envoi.notifier).
    whatsapp_template_news: str = ""

    # ── Propriétés dérivées ───────────────────────────────────────────────

    @property
    def call_parts(self) -> list[int]:
        """Les durées des parties, en secondes (au moins 30 chacune)."""
        return [max(int(x), 30) for x in self.call_parts_seconds.split(",") if x.strip()]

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
