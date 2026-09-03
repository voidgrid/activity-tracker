"""add insight rule predictor score

Revision ID: 3f2a1c9d8e7b
Revises: d4e8f1a2b3c4
Create Date: 2026-09-03 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '3f2a1c9d8e7b'
down_revision: Union[str, Sequence[str], None] = 'd4e8f1a2b3c4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add insight_rules.predictor_score: when true, the leg is a *score*
    predictor — its grid cell shows the activity score on the offset day
    (total across every scored category, or just predictor_category_id's
    category when set) instead of a checked/not-checked match count.
    Existing rows default false, so their behavior is unchanged. Additive
    only — no FK'd column, no nullability change, so no batch mode needed
    (same shape as the c6ad8b177290 `negate` migration)."""
    op.add_column(
        'insight_rules',
        sa.Column('predictor_score', sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    """Drop insight_rules.predictor_score."""
    op.drop_column('insight_rules', 'predictor_score')
