"""
Le modèle de données.

- Phase 0 : ce qu'il faut pour qu'un message entre, soit traité, et qu'une
  réponse sorte — durablement, et en le comptant (membres, accords, messages,
  tâches, appels aux modèles).
- Phases 1 et 2 : le profil, les demandes, les mises en relation, les
  décisions de l'équipe et ses réglages.

Les tables des phases suivantes arrivent avec leur phase (retours après
rencontre en phase 4, appels en phase 3), par révision Alembic : une table sans code qui l'écrit ni test qui
la lit est un schéma deviné.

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

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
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


# ── Phase 1 : le profil ───────────────────────────────────────────────────────

# La dimension des embeddings (Gemini `gemini-embedding-001`, réduit à 768).
# La changer = une révision Alembic ET un recalcul de tous les vecteurs.
DIMENSIONS = 768


class ProfileSource(enum.StrEnum):
    """D'où vient la valeur d'un champ du profil — et qui peut l'écraser."""
    AI = "ia"            # déduite d'une conversation : l'IA peut la mettre à jour
    MEMBER = "membre"    # dite ou corrigée explicitement par le membre
    ADMIN = "admin"      # posée par l'équipe : rien d'automatique ne l'écrase


class MemberProfile(Base):
    """
    Ce que BeRing sait d'un membre, structuré pour le matching.

    Chiffré : tout ce qui identifie ou raconte (entreprise, rôle, projets,
    besoins, apports, résumé). En clair : les catégories FERMÉES (secteur,
    taille, région, stade), parce que le matching filtre dessus en SQL et
    qu'elles n'identifient personne seules ; et les vecteurs, nécessaires à la
    recherche sémantique (on ne peut pas chercher dans un chiffré).

    `field_sources` dit, champ par champ, qui l'a écrit : une valeur dite par
    le membre (ou corrigée) n'est jamais écrasée par une déduction de l'IA —
    règle reprise de Bhoa.
    """
    __tablename__ = "member_profiles"

    member_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("members.id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[str | None] = mapped_column(EncryptedString)
    company: Mapped[str | None] = mapped_column(EncryptedString)
    sector: Mapped[str | None] = mapped_column(String(32))
    company_size: Mapped[str | None] = mapped_column(String(16))
    region: Mapped[str | None] = mapped_column(String(16))
    stage: Mapped[str | None] = mapped_column(String(16))
    projects: Mapped[str | None] = mapped_column(EncryptedString)
    needs: Mapped[list[str] | None] = mapped_column(EncryptedJSON)
    offers: Mapped[list[str] | None] = mapped_column(EncryptedJSON)
    # Où la personne en est (dirige, ne travaille plus…) : décide de ce qu'on lui demande.
    situation: Mapped[str | None] = mapped_column(String(16))
    # La mémoire détaillée : rubrique → faits (`prompts/rubriques.py`).
    details: Mapped[dict[str, list[str]] | None] = mapped_column(EncryptedJSON)
    field_sources: Mapped[dict[str, str]] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb"))
    # Le membre a vu son résumé et l'a dit juste.
    confirmed_at: Mapped[datetime | None] = _horodatage()
    # Signalé à l'équipe comme expert probable (une fois).
    expert_flagged_at: Mapped[datetime | None] = _horodatage()
    # Le résumé « voici ce que j'ai retenu » est parti (une fois, quand le
    # profil devient suffisant ; puis à la demande).
    summary_sent_at: Mapped[datetime | None] = _horodatage()
    # Les champs déjà demandés au membre : on ne repose pas une question
    # restée sans réponse (« zéro friction »). Une relance qui creuse le même
    # sujet s'ajoute avec son rang : « role », « role+1 », « role+2 ».
    asked_fields: Mapped[list[str]] = mapped_column(
        ARRAY(String(16)), default=list, server_default=text("'{}'"))
    offers_embedding: Mapped[list[float] | None] = mapped_column(Vector(DIMENSIONS))
    needs_embedding: Mapped[list[float] | None] = mapped_column(Vector(DIMENSIONS))
    embedding_model: Mapped[str | None] = mapped_column(String(64))
    embedded_at: Mapped[datetime | None] = _horodatage()
    # La mémoire résumée des échanges qui ne tiennent plus dans le prompt
    # (§ 6.1), et la date du dernier message qu'elle couvre.
    memory: Mapped[str | None] = mapped_column(EncryptedString)
    memory_until: Mapped[datetime | None] = _horodatage()
    # Dernière recherche PROACTIVE pour ce membre (§ 4.7), pour l'espacer.
    proactive_checked_at: Mapped[datetime | None] = _horodatage()
    # Dernier point de la semaine (§ 4.8) : des nouvelles demandées par BeRing.
    checkin_at: Mapped[datetime | None] = _horodatage()
    # Dernière suggestion de la semaine, ou dernière fois où rien ne s'imposait.
    suggested_at: Mapped[datetime | None] = _horodatage()
    created_at: Mapped[datetime] = _horodatage(server_default=func.now())
    updated_at: Mapped[datetime] = _horodatage(server_default=func.now(), onupdate=func.now())


# ── Phase 2 : demandes et mises en relation ───────────────────────────────────

class RequestStatus(enum.StrEnum):
    SUGGESTED = "suggeree"     # une idée de BeRing, sans réponse : pas encore une demande
    DRAFT = "brouillon"        # en cours de précision (deux questions au plus)
    OPEN = "ouverte"           # cherchée ; sans bon profil, elle attend le suivant
    MATCHING = "en_cours"      # une proposition est en cours
    SATISFIED = "satisfaite"   # une mise en relation a eu lieu
    EXPIRED = "expiree"
    CANCELLED = "annulee"


class MatchRequest(Base):
    """Une demande d'un membre (« un CFO à temps partiel qui connaît le seed »)."""
    __tablename__ = "requests"
    __table_args__ = (Index("ix_requests_member_status", "member_id", "status"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    member_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("members.id", ondelete="CASCADE"))
    status: Mapped[RequestStatus] = mapped_column(_statut(RequestStatus, "request_status"))
    # La demande, reformulée et complétée au fil des précisions. (Pas `text` :
    # le nom masquerait `sqlalchemy.text` dans le corps de la classe.)
    body: Mapped[str] = mapped_column(EncryptedString)
    clarifications: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    embedding: Mapped[list[float] | None] = mapped_column(Vector(DIMENSIONS))
    # whatsapp, appel, suggestion
    source: Mapped[str] = mapped_column(String(16), default="whatsapp")
    expires_at: Mapped[datetime | None] = _horodatage()
    # Le profil demandé manque au cercle (services/besoins.py) : depuis quand, quel
    # type (vocabulaire fermé, en clair : l'équipe compte dessus), et en quelques mots.
    uncovered_at: Mapped[datetime | None] = _horodatage()
    missing_profile: Mapped[str | None] = mapped_column(String(16))
    missing_label: Mapped[str | None] = mapped_column(EncryptedString)
    # Quand le répertoire externe a été consulté (une fois par demande), et les
    # sources proposées (clés de `repertoire.SOURCES` ; vide : aucune ne convenait).
    referred_at: Mapped[datetime | None] = _horodatage()
    referrals: Mapped[list[str] | None] = mapped_column(ARRAY(String(32)))
    created_at: Mapped[datetime] = _horodatage(server_default=func.now())
    updated_at: Mapped[datetime] = _horodatage(server_default=func.now(), onupdate=func.now())


class MatchStatus(enum.StrEnum):
    """Le double opt-in, dans l'ordre de la spécification (§ 4.4, 4.5)."""
    PROPOSED_A = "propose_a"         # profil anonymisé de B présenté à A
    DECLINED_A = "refuse_a"
    AWAITING_ADMIN = "attente_admin"  # A a accepté ; l'équipe valide (si activé)
    REJECTED_ADMIN = "refuse_admin"
    PROPOSED_B = "propose_b"         # profil anonymisé de A présenté à B
    DECLINED_B = "refuse_b"
    INTRODUCED = "presente"          # les deux ont accepté : numéros échangés
    EXPIRED = "expire"               # pas de réponse dans le délai (refus doux)
    CANCELLED = "annule"             # un des deux est parti, en pause…


# Les statuts où la proposition attend encore quelqu'un.
MATCH_ACTIFS = (MatchStatus.PROPOSED_A, MatchStatus.AWAITING_ADMIN, MatchStatus.PROPOSED_B)


class Match(Base):
    """
    Une mise en relation proposée : A (qui demande) et B (qui peut aider).
    `code` est court et lisible : c'est par lui que l'équipe valide sur WhatsApp
    (« ✅ K7M2 ») et que les boutons désignent la proposition.
    """
    __tablename__ = "matches"
    __table_args__ = (
        Index("ix_matches_a_status", "member_a_id", "status"),
        Index("ix_matches_b_status", "member_b_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(8), unique=True)
    request_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("requests.id", ondelete="SET NULL"))
    member_a_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("members.id", ondelete="CASCADE"))
    member_b_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("members.id", ondelete="CASCADE"))
    status: Mapped[MatchStatus] = mapped_column(_statut(MatchStatus, "match_status"))
    score: Mapped[int] = mapped_column(Integer)
    # La raison du match, pour A (dans sa langue) et pour B (dans la sienne).
    reason_a: Mapped[str] = mapped_column(EncryptedString)
    reason_b: Mapped[str] = mapped_column(EncryptedString)
    # L'aperçu ANONYME de chacun, écrit pour l'autre et dans SA langue :
    # `preview_a` décrit A à B, `preview_b` décrit B à A. Les champs du profil
    # sont dans la langue de leur auteur ; un néerlandophone ne lit pas
    # forcément le profil d'un francophone.
    preview_a: Mapped[str] = mapped_column(EncryptedString)
    preview_b: Mapped[str] = mapped_column(EncryptedString)
    refusal_reason: Mapped[str | None] = mapped_column(EncryptedString)
    admin_comment: Mapped[str | None] = mapped_column(EncryptedString)
    proposed_a_at: Mapped[datetime | None] = _horodatage()
    answered_a_at: Mapped[datetime | None] = _horodatage()
    proposed_b_at: Mapped[datetime | None] = _horodatage()
    answered_b_at: Mapped[datetime | None] = _horodatage()
    introduced_at: Mapped[datetime | None] = _horodatage()
    # Le refus de B a été transmis à A (avec ou sans raison).
    refusal_relayed_at: Mapped[datetime | None] = _horodatage()
    created_at: Mapped[datetime] = _horodatage(server_default=func.now())
    updated_at: Mapped[datetime] = _horodatage(server_default=func.now(), onupdate=func.now())


class AdminAction(Base):
    """Tout ce que l'équipe décide sur WhatsApp, gardé (§ 5 : « tout est enregistré »)."""
    __tablename__ = "admin_actions"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    admin_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("members.id", ondelete="SET NULL"))
    # valider, refuser, ajouter_membre, changer_type, pause, reprise, validation…
    action: Mapped[str] = mapped_column(String(32))
    match_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("matches.id", ondelete="SET NULL"))
    target_member_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("members.id", ondelete="SET NULL"))
    comment: Mapped[str | None] = mapped_column(EncryptedString)
    created_at: Mapped[datetime] = _horodatage(server_default=func.now())


class AppSetting(Base):
    """Les réglages que l'équipe change en conversation (« validation off »)."""
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[Any] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = _horodatage(server_default=func.now(), onupdate=func.now())


# ── Phase 4 : après la rencontre ──────────────────────────────────────────────

class Feedback(Base):
    """
    Le retour d'un membre après une mise en relation (§ 4.6, § 7.4), par un lien
    à jeton, sans compte. Seule l'empreinte du jeton est gardée : la base ne
    suffit pas à ouvrir le formulaire de quelqu'un.
    """
    __tablename__ = "feedbacks"
    __table_args__ = (
        UniqueConstraint("match_id", "member_id", name="uq_feedbacks_match_membre"),
        CheckConstraint("rating IS NULL OR rating BETWEEN 1 AND 5", name="note"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    match_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"))
    # Celui qui répond ; le retour porte sur l'AUTRE membre du match.
    member_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("members.id", ondelete="CASCADE"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = _horodatage()
    answered_at: Mapped[datetime | None] = _horodatage()
    happened: Mapped[bool | None] = mapped_column(Boolean)
    rating: Mapped[int | None] = mapped_column(SmallInteger)
    # Pour l'équipe seulement : jamais cité à un autre membre (§ 8).
    comment: Mapped[str | None] = mapped_column(EncryptedString)
    # D'où vient la réponse : la page du lien (`lien`), ou un appel (`appel`), où
    # BeRing a demandé naturellement si la rencontre avait eu lieu.
    source: Mapped[str] = mapped_column(String(8), default="lien", server_default="lien")
    created_at: Mapped[datetime] = _horodatage(server_default=func.now())


# ── Phase 3 : les appels ──────────────────────────────────────────────────────

class CallStatus(enum.StrEnum):
    PLANNED = "prevu"      # le lien est parti ; personne n'est encore entré
    LIVE = "en_cours"      # quelqu'un est dans la salle (ou en est sorti sans raccrocher)
    DONE = "termine"       # raccroché, ou temps écoulé : le compte rendu peut s'écrire
    EXPIRED = "expire"     # le lien a vieilli sans servir


class Call(Base):
    """
    Un appel vocal avec BeRing, dans la salle du site (`/appel/<code>`). Le code
    du lien EST l'autorisation : seule son empreinte est gardée, comme pour les
    retours. Le lien sert une fois (un appel), et peut être rouvert tant que
    l'appel n'est pas terminé (réseau coupé, page rechargée).

    La transcription et le compte rendu sont chiffrés : ce sont les paroles du
    membre. Le compte rendu nourrit la mémoire de toute la plateforme (les tours
    WhatsApp et l'appel suivant le lisent).
    """
    __tablename__ = "calls"
    __table_args__ = (Index("ix_calls_member_created", "member_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    member_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("members.id", ondelete="CASCADE"))
    code_hash: Mapped[str] = mapped_column(String(64), unique=True)
    status: Mapped[CallStatus] = mapped_column(_statut(CallStatus, "call_status"),
                                               default=CallStatus.PLANNED)
    expires_at: Mapped[datetime] = _horodatage()
    started_at: Mapped[datetime | None] = _horodatage()
    ended_at: Mapped[datetime | None] = _horodatage()
    # Le temps passé en ligne, mesuré par le serveur (toutes connexions comprises).
    seconds: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    # La dernière partie atteinte (1, 2, 3) : une page rechargée reprend là.
    part: Mapped[int] = mapped_column(SmallInteger, default=0, server_default=text("0"))
    # [{"partie": 2, "qui": "membre" | "bering", "texte": "…"}], dans l'ordre.
    transcript: Mapped[list[dict[str, Any]] | None] = mapped_column(EncryptedJSON)
    summary: Mapped[str | None] = mapped_column(EncryptedString)
    summarized_at: Mapped[datetime | None] = _horodatage()
    created_at: Mapped[datetime] = _horodatage(server_default=func.now())
    updated_at: Mapped[datetime] = _horodatage(server_default=func.now(), onupdate=func.now())
