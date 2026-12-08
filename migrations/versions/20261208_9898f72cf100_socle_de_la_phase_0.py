"""socle de la phase 0 : membres, consentements, messages, file de tâches, appels aux modèles

pgvector est activé dès ici (la recherche de profils de la phase 2 en aura besoin),
même si aucune colonne vectorielle n'existe encore.

Révision : 9898f72cf100
Précédente : aucune
Créée le : 2026-12-08 09:40:20.762792
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '9898f72cf100'
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table('jobs',
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('kind', sa.String(length=64), nullable=False),
    sa.Column('payload', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('status', sa.Enum('en_attente', 'en_cours', 'faite', 'abandonnee', name='job_status', native_enum=False, create_constraint=True, length=24), nullable=False),
    sa.Column('dedup_key', sa.String(length=160), nullable=True),
    sa.Column('concurrency_key', sa.String(length=160), nullable=True),
    sa.Column('run_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('attempts', sa.Integer(), nullable=False),
    sa.Column('max_attempts', sa.Integer(), nullable=False),
    sa.Column('locked_until', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_error', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_jobs'))
    )
    op.create_index('ix_jobs_concurrency_running', 'jobs', ['concurrency_key'], unique=False, postgresql_where=sa.text("status = 'en_cours'"))
    op.create_index('ix_jobs_ready', 'jobs', ['run_at'], unique=False, postgresql_where=sa.text("status = 'en_attente'"))
    op.create_index('uq_jobs_dedup_waiting', 'jobs', ['dedup_key'], unique=True, postgresql_where=sa.text("status = 'en_attente' AND dedup_key IS NOT NULL"))
    op.create_table('members',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('phone', sa.String(length=20), nullable=False),
    sa.Column('status', sa.Enum('prospect', 'actif', 'pause', 'supprime', name='member_status', native_enum=False, create_constraint=True, length=24), server_default='prospect', nullable=False),
    sa.Column('member_type', sa.Enum('demandeur', 'hybride', 'expert', name='member_type', native_enum=False, create_constraint=True, length=24), nullable=True),
    sa.Column('is_admin', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('first_name', sa.Text(), nullable=True),
    sa.Column('last_name', sa.Text(), nullable=True),
    sa.Column('email', sa.Text(), nullable=True),
    sa.Column('wa_profile_name', sa.Text(), nullable=True),
    sa.Column('preferred_language', sa.String(length=2), nullable=True),
    sa.Column('languages', postgresql.ARRAY(sa.String(length=2)), server_default=sa.text("'{}'"), nullable=False),
    sa.Column('source', sa.String(length=16), nullable=False),
    sa.Column('last_inbound_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_members')),
    sa.UniqueConstraint('phone', name=op.f('uq_members_phone'))
    )
    op.create_table('consents',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('member_id', sa.Uuid(), nullable=False),
    sa.Column('kind', sa.Enum('contact_whatsapp', 'profil_et_appels', 'partage_anonymise', 'retours_agreges', name='consent_kind', native_enum=False, create_constraint=True, length=24), nullable=False),
    sa.Column('granted', sa.Boolean(), nullable=False),
    sa.Column('text_version', sa.String(length=40), nullable=False),
    sa.Column('source', sa.String(length=16), nullable=False),
    sa.Column('recorded_at', sa.DateTime(timezone=True), server_default=sa.text('clock_timestamp()'), nullable=False),
    sa.ForeignKeyConstraint(['member_id'], ['members.id'], name=op.f('fk_consents_member_id_members'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_consents'))
    )
    op.create_index('ix_consents_member_kind', 'consents', ['member_id', 'kind', 'recorded_at'], unique=False)
    op.create_table('llm_calls',
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('provider', sa.String(length=16), nullable=False),
    sa.Column('model', sa.String(length=64), nullable=False),
    sa.Column('role', sa.String(length=16), nullable=False),
    sa.Column('purpose', sa.String(length=48), nullable=False),
    sa.Column('member_id', sa.Uuid(), nullable=True),
    sa.Column('ok', sa.Boolean(), nullable=False),
    sa.Column('error_kind', sa.String(length=48), nullable=True),
    sa.Column('input_tokens', sa.Integer(), nullable=False),
    sa.Column('output_tokens', sa.Integer(), nullable=False),
    sa.Column('cached_input_tokens', sa.Integer(), nullable=False),
    sa.Column('cache_write_tokens', sa.Integer(), nullable=False),
    sa.Column('latency_ms', sa.Integer(), nullable=False),
    sa.Column('cost_usd_micro', sa.BigInteger(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['member_id'], ['members.id'], name=op.f('fk_llm_calls_member_id_members'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_llm_calls'))
    )
    op.create_index('ix_llm_calls_created', 'llm_calls', ['created_at'], unique=False)
    op.create_table('messages',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('member_id', sa.Uuid(), nullable=False),
    sa.Column('channel', sa.String(length=16), nullable=False),
    sa.Column('direction', sa.Enum('in', 'out', name='message_direction', native_enum=False, create_constraint=True, length=24), nullable=False),
    sa.Column('wa_message_id', sa.String(length=160), nullable=True),
    sa.Column('kind', sa.String(length=16), nullable=False),
    sa.Column('body', sa.Text(), nullable=True),
    sa.Column('payload', sa.Text(), nullable=True),
    sa.Column('status', sa.Enum('recu', 'en_cours', 'traite', 'ignore', 'echec', 'a_envoyer', 'envoye', 'delivre', 'lu', 'non_delivre', name='message_status', native_enum=False, create_constraint=True, length=24), nullable=False),
    sa.Column('reply_to', sa.String(length=160), nullable=True),
    sa.Column('error_code', sa.Integer(), nullable=True),
    sa.Column('error_title', sa.String(length=200), nullable=True),
    sa.Column('wa_timestamp', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['member_id'], ['members.id'], name=op.f('fk_messages_member_id_members'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_messages')),
    sa.UniqueConstraint('wa_message_id', name=op.f('uq_messages_wa_message_id'))
    )
    op.create_index('ix_messages_member_created', 'messages', ['member_id', 'created_at'], unique=False)
    op.create_index('ix_messages_queue', 'messages', ['member_id', 'status'], unique=False, postgresql_where=sa.text("direction = 'in' AND status = 'recu'"))


def downgrade() -> None:
    op.drop_index('ix_messages_queue', table_name='messages', postgresql_where=sa.text("direction = 'in' AND status = 'recu'"))
    op.drop_index('ix_messages_member_created', table_name='messages')
    op.drop_table('messages')
    op.drop_index('ix_llm_calls_created', table_name='llm_calls')
    op.drop_table('llm_calls')
    op.drop_index('ix_consents_member_kind', table_name='consents')
    op.drop_table('consents')
    op.drop_table('members')
    op.drop_index('uq_jobs_dedup_waiting', table_name='jobs', postgresql_where=sa.text("status = 'en_attente' AND dedup_key IS NOT NULL"))
    op.drop_index('ix_jobs_ready', table_name='jobs', postgresql_where=sa.text("status = 'en_attente'"))
    op.drop_index('ix_jobs_concurrency_running', table_name='jobs', postgresql_where=sa.text("status = 'en_cours'"))
    op.drop_table('jobs')
    # L'extension vector reste en place : elle ne contient aucune donnée.
