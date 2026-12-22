"""situation et memoire detaillee

Révision : c3f1a7d2e845
Précédente : 009a17373615
Créée le : 2026-12-22
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'c3f1a7d2e845'
down_revision: str | None = '009a17373615'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('member_profiles', sa.Column('situation', sa.String(length=16), nullable=True))
    # Chiffrée : un objet JSON {rubrique: [faits]}.
    op.add_column('member_profiles', sa.Column('details', sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column('member_profiles', 'details')
    op.drop_column('member_profiles', 'situation')
