"""besoins non couverts

Révision : c4a9f1e6b702
Précédente : b7d2e5f8a301
Créée le : 2026-12-24
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'c4a9f1e6b702'
down_revision: str | None = 'b7d2e5f8a301'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('requests', sa.Column('uncovered_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('requests', sa.Column('missing_profile', sa.String(length=16), nullable=True))
    # Chiffré : il vient de la demande du membre.
    op.add_column('requests', sa.Column('missing_label', sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column('requests', 'missing_label')
    op.drop_column('requests', 'missing_profile')
    op.drop_column('requests', 'uncovered_at')
