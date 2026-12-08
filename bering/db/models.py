"""
Le modèle de données de la phase 0 : ce qu'il faut pour qu'un message entre,
soit traité, et qu'une réponse sorte — durablement, et en le comptant.

Les tables des phases suivantes (profil détaillé, demandes, mises en relation,
retours, appels) arrivent avec leur phase, par révision Alembic : une table
sans code qui l'écrit ni test qui la lit est un schéma deviné.

Conventions, différentes de Bhoa à dessein :
- clés primaires UUID natives (Bhoa : chaînes) ;
- horodatages `timestamptz` en UTC (Bhoa : flottants `time.time()`) ;
- statuts en VARCHAR + contrainte CHECK nommée : une faute de frappe dans un
  statut échoue à l'écriture, pas trois semaines plus tard dans un rapport.
"""
from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from bering.core.chiffrement import EncryptedJSON, EncryptedString

# Des noms de contraintes STABLES : sans eux, `alembic --autogenerate` voit des
# différences fantômes et finit par ne plus être lu (leçon de Bhoa).
CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=CONVENTION)


def _statut(enum_cls: type[enum.Enum], nom: str) -> Enum:
    """Un statut : VARCHAR + CHECK nommé, valeurs = celles de l'énumération."""
    return Enum(enum_cls, name=nom, native_enum=False, create_constraint=True,
                length=24, values_callable=lambda e: [m.value for m in e],
                validate_strings=True)


def contraintes_de_statut(metadata: MetaData) -> dict[str, tuple[str, frozenset[str]]]:
    """
    Les CHECK posés par `_statut`, par nom : {nom: (table, valeurs permises)}.

    Alembic ne compare pas ces contraintes « liées à un type » (il ne voit que
    celles de la base, et croit qu'il faut les supprimer) : `migrations/env.py`
    les écarte, et `tests/test_migrations.py` vérifie lui-même que la base
    permet exactement les valeurs du code — un statut ajouté sans révision
    échouerait sinon à la première écriture, en production.
    """
    gabarit = metadata.naming_convention["ck"]
    trouvees: dict[str, tuple[str, frozenset[str]]] = {}
    for table in metadata.tables.values():
        for colonne in table.columns:
            type_ = colonne.type
            if isinstance(type_, Enum) and type_.create_constraint and not type_.native_enum:
                nom = gabarit % {"table_name": table.name, "constraint_name": type_.name}
                trouvees[nom] = (table.name, frozenset(type_.enums))
    return trouvees


def _horodatage(**kwargs) -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), **kwargs)


# ── Les membres ───────────────────────────────────────────────────────────────

class MemberStatus(enum.StrEnum):
    PROSPECT = "prospect"    # connu (site, mail, premier message), pas encore onboardé
    ACTIVE = "actif"
    PAUSED = "pause"         # ne reçoit plus de propositions, sur sa demande
    DELETED = "supprime"     # demande de suppression : données effacées, ligne-témoin


class MemberType(enum.StrEnum):
    SEEKER = "demandeur"
    HYBRID = "hybride"
    EXPERT = "expert"        # attribué par l'équipe seulement


class Member(Base):
    __tablename__ = "members"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # E.164 sans « + » (cf. core/telephone.py). En clair : c'est la clé de
    # recherche du webhook.
    phone: Mapped[str] = mapped_column(String(20), unique=True)
    status: Mapped[MemberStatus] = mapped_column(
        _statut(MemberStatus, "member_status"), default=MemberStatus.PROSPECT,
        server_default=MemberStatus.PROSPECT.value)
    member_type: Mapped[MemberType | None] = mapped_column(_statut(MemberType, "member_type"))
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))

    first_name: Mapped[str | None] = mapped_column(EncryptedString)
    last_name: Mapped[str | None] = mapped_column(EncryptedString)
    email: Mapped[str | None] = mapped_column(EncryptedString)
    # Le nom que la personne s'est donné dans WhatsApp, tel que Meta l'envoie.
    wa_profile_name: Mapped[str | None] = mapped_column(EncryptedString)

    # Langue des messages qu'on lui écrit ; langues qu'elle parle (matching).
    preferred_language: Mapped[str | None] = mapped_column(String(2))
    languages: Mapped[list[str]] = mapped_column(
        ARRAY(String(2)), default=list, server_default=text("'{}'"))
    source: Mapped[str] = mapped_column(String(16), default="whatsapp")

    # Le dernier message REÇU de ce membre : il ouvre la fenêtre de 24 h de
    # Meta, hors de laquelle seul un modèle de message approuvé peut partir.
    last_inbound_at: Mapped[datetime | None] = _horodatage()

    created_at: Mapped[datetime] = _horodatage(server_default=func.now())
    updated_at: Mapped[datetime] = _horodatage(server_default=func.now(), onupdate=func.now())


class ConsentKind(enum.StrEnum):
    # Être contacté sur WhatsApp à notre initiative (exigence de Meta).
    WHATSAPP_CONTACT = "contact_whatsapp"
    # Traitement du profil et des appels (enregistrement, transcription).
    PROFILE_AND_CALLS = "profil_et_appels"
    # Partage d'informations anonymisées pendant le matching.
    ANONYMIZED_SHARING = "partage_anonymise"
    # Utilisation agrégée des retours après rencontre.
    AGGREGATED_FEEDBACK = "retours_agreges"


class Consent(Base):
    """
    Le registre des consentements : on AJOUTE une ligne, on n'en modifie
    jamais. Un retrait est une nouvelle ligne `granted=false` ; l'état courant
    est la dernière ligne par (membre, type). C'est ce qu'on montre si on nous
    demande « quand cette personne a-t-elle accepté, et quel texte ? ».
    """
    __tablename__ = "consents"
    __table_args__ = (Index("ix_consents_member_kind", "member_id", "kind", "recorded_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    member_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("members.id", ondelete="CASCADE"))
    kind: Mapped[ConsentKind] = mapped_column(_statut(ConsentKind, "consent_kind"))
    granted: Mapped[bool] = mapped_column(Boolean)
    # La version du texte accepté (« site-2026-12-v1 ») et d'où vient l'accord.
    text_version: Mapped[str] = mapped_column(String(40))
    source: Mapped[str] = mapped_column(String(16))
    # `clock_timestamp()` et non `now()` : deux décisions dans la même
    # transaction (accord puis retrait) doivent rester ordonnées.
    recorded_at: Mapped[datetime] = _horodatage(server_default=func.clock_timestamp())


# ── Les messages ──────────────────────────────────────────────────────────────

class Direction(enum.StrEnum):
    IN = "in"
    OUT = "out"


class MessageStatus(enum.StrEnum):
    # Entrant : la file de travail.
    RECEIVED = "recu"          # en attente d'un tour
    PROCESSING = "en_cours"    # un tour le traite
    DONE = "traite"
    IGNORED = "ignore"         # type non lu, trop ancien, numéro hors service…
    FAILED = "echec"
    # Sortant : la livraison, dans l'ordre où Meta l'annonce.
    PENDING = "a_envoyer"      # journalisé, pas encore accepté par Meta
    SENT = "envoye"
    DELIVERED = "delivre"
    READ = "lu"
    UNDELIVERED = "non_delivre"


class Message(Base):
    """
    Le fil de chaque membre, dans les deux sens : c'est l'historique de
    conversation (la mémoire s'en nourrira), ET la file des messages entrants,
    ET le suivi de livraison des sortants.

    `wa_message_id` (le `wamid` de Meta) est UNIQUE : une notification que Meta
    rejoue — il le fait dès qu'on tarde à répondre — n'insère rien de plus,
    donc ne déclenche pas deux réponses. L'idempotence tient à la base, pas à
    la mémoire du processus.
    """
    __tablename__ = "messages"
    __table_args__ = (
        Index("ix_messages_member_created", "member_id", "created_at"),
        Index("ix_messages_queue", "member_id", "status",
              postgresql_where=text("direction = 'in' AND status = 'recu'")),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    member_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("members.id", ondelete="CASCADE"))
    channel: Mapped[str] = mapped_column(String(16), default="whatsapp")
    direction: Mapped[Direction] = mapped_column(_statut(Direction, "message_direction"))
    wa_message_id: Mapped[str | None] = mapped_column(String(160), unique=True)
    # text, template, interactive, audio, image, document, reaction, other…
    kind: Mapped[str] = mapped_column(String(16))
    body: Mapped[str | None] = mapped_column(EncryptedString)
    # Ce qui n'est pas du texte : paramètres d'un modèle, choix d'une liste.
    payload: Mapped[Any | None] = mapped_column(EncryptedJSON)
    status: Mapped[MessageStatus] = mapped_column(_statut(MessageStatus, "message_status"))
    # Le `wamid` du message auquel celui-ci répond.
    reply_to: Mapped[str | None] = mapped_column(String(160))
    # Un CODE de Meta et son intitulé court ; jamais un contenu.
    error_code: Mapped[int | None] = mapped_column(Integer)
    error_title: Mapped[str | None] = mapped_column(String(200))
    # L'heure annoncée par WhatsApp (entrant) ; la nôtre est `created_at`.
    wa_timestamp: Mapped[datetime | None] = _horodatage()
    created_at: Mapped[datetime] = _horodatage(server_default=func.now())
    updated_at: Mapped[datetime] = _horodatage(server_default=func.now(), onupdate=func.now())


# ── La file de tâches ─────────────────────────────────────────────────────────

class JobStatus(enum.StrEnum):
    QUEUED = "en_attente"
    RUNNING = "en_cours"
    DONE = "faite"
    DEAD = "abandonnee"   # trop d'échecs : à regarder


class Job(Base):
    """
    Une tâche durable : tout ce qui doit arriver PLUS TARD ou SANS BLOQUER le
    webhook (jouer un tour, relancer dans trois jours, envoyer un retour).

    Bhoa jouait ses tours dans des tâches en mémoire, puis balayait la base
    toutes les 30 s pour rattraper ce qu'un redémarrage avait coupé. Ici la
    tâche EST en base dès sa création : un redémarrage ne perd rien, et le
    planificateur de la phase 4 n'est qu'une tâche avec une date.

    `payload` ne porte que des identifiants, jamais un contenu : il est en
    clair (JSONB) pour être lisible quand on enquête.
    """
    __tablename__ = "jobs"
    __table_args__ = (
        Index("ix_jobs_ready", "run_at", postgresql_where=text("status = 'en_attente'")),
        # Une seule tâche EN ATTENTE par clé : trois messages en rafale ne
        # créent qu'un tour, qui les lira ensemble.
        Index("uq_jobs_dedup_waiting", "dedup_key", unique=True,
              postgresql_where=text("status = 'en_attente' AND dedup_key IS NOT NULL")),
        Index("ix_jobs_concurrency_running", "concurrency_key",
              postgresql_where=text("status = 'en_cours'")),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    status: Mapped[JobStatus] = mapped_column(_statut(JobStatus, "job_status"),
                                              default=JobStatus.QUEUED)
    dedup_key: Mapped[str | None] = mapped_column(String(160))
    # Deux tâches de même clé ne tournent jamais en même temps (un membre =
    # un tour à la fois).
    concurrency_key: Mapped[str | None] = mapped_column(String(160))
    run_at: Mapped[datetime] = _horodatage(server_default=func.now())
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=5)
    locked_until: Mapped[datetime | None] = _horodatage()
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _horodatage(server_default=func.now())
    updated_at: Mapped[datetime] = _horodatage(server_default=func.now(), onupdate=func.now())
    finished_at: Mapped[datetime | None] = _horodatage()


# ── Le compteur des appels aux modèles ────────────────────────────────────────

class LlmCall(Base):
    """
    Chaque appel à un modèle, réussi ou non : fournisseur, modèle, rôle, jetons,
    durée. C'est ce qui dit où partent les crédits (les 2 000 € de Start it @KBC
    compris) et ce qui coûte : dans Bhoa, la clôture de sujet faisait 97 % de la
    facture, et seul ce genre de journal l'a montré.

    `cost_usd_micro` n'est rempli que si le tarif du modèle est CONNU
    (`llm/tarifs.py`) : un coût deviné ressemble à un coût mesuré.
    """
    __tablename__ = "llm_calls"
    __table_args__ = (Index("ix_llm_calls_created", "created_at"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    provider: Mapped[str] = mapped_column(String(16))
    model: Mapped[str] = mapped_column(String(64))
    role: Mapped[str] = mapped_column(String(16))
    # Ce que l'appel servait (« reponse_accueil », « extraction_profil »…).
    purpose: Mapped[str] = mapped_column(String(48))
    member_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("members.id", ondelete="SET NULL"))
    ok: Mapped[bool] = mapped_column(Boolean)
    error_kind: Mapped[str | None] = mapped_column(String(48))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cached_input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_write_tokens: Mapped[int] = mapped_column(Integer, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd_micro: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = _horodatage(server_default=func.now())
