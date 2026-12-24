"""suggestion de la semaine

Révision : d5b8c3a2f917
Précédente : c4a9f1e6b702
Créée le : 2026-12-24
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'd5b8c3a2f917'
down_revision: str | None = 'c4a9f1e6b702'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

AVANT = ('brouillon', 'ouverte', 'en_cours', 'satisfaite', 'expiree', 'annulee')


def _statuts(valeurs: tuple[str, ...]) -> None:
    # Le nom complet, tel quel : sans `op.f`, la convention de nommage le préfixerait encore.
    op.drop_constraint(op.f('ck_requests_request_status'), 'requests', type_='check')
    op.create_check_constraint(op.f('ck_requests_request_status'), 'requests',
                               "status IN (" + ", ".join(f"'{v}'" for v in valeurs) + ")")


def upgrade() -> None:
    _statuts(('suggeree', *AVANT))
    op.add_column('member_profiles',
                  sa.Column('suggested_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column('member_profiles', 'suggested_at')
    # Une suggestion n'a jamais été une demande : elle n'existe pas dans l'ancien schéma.
    op.execute("DELETE FROM requests WHERE status = 'suggeree'")
    _statuts(AVANT)
