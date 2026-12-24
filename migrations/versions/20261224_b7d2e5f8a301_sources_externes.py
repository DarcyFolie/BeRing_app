"""sources externes proposees pour une demande

Révision : b7d2e5f8a301
Précédente : c3f1a7d2e845
Créée le : 2026-12-24
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = 'b7d2e5f8a301'
down_revision: str | None = 'c3f1a7d2e845'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('requests', sa.Column('referred_at', sa.DateTime(timezone=True), nullable=True))
    # Les clés des sources proposées (bering/repertoire.py), vide si aucune ne convenait.
    op.add_column('requests', sa.Column('referrals', postgresql.ARRAY(sa.String(length=32)),
                                        nullable=True))


def downgrade() -> None:
    op.drop_column('requests', 'referrals')
    op.drop_column('requests', 'referred_at')
