"""add insight rule negate

Revision ID: c6ad8b177290
Revises: 594f80ce4184
Create Date: 2026-08-01 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c6ad8b177290'
down_revision: Union[str, Sequence[str], None] = '594f80ce4184'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add insight_rules.negate: when true, a leg matches days the
    predictor was NOT checked on the offset day, instead of days it was.
    Existing rows default false, so their behavior is unchanged."""
    op.add_column(
        'insight_rules',
        sa.Column('negate', sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    """Drop insight_rules.negate."""
    op.drop_column('insight_rules', 'negate')
