"""add insight rules

Revision ID: f60422128b72
Revises: 99f38a2da5e4
Create Date: 2026-07-31 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'f60422128b72'
down_revision: Union[str, Sequence[str], None] = '99f38a2da5e4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add the insight_rules table: user-defined predictor -> target rules."""
    op.create_table(
        "insight_rules",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("target_activity_id", sa.Integer(), sa.ForeignKey("activities.id"), nullable=False),
        sa.Column("predictor_activity_id", sa.Integer(), sa.ForeignKey("activities.id"), nullable=False),
        sa.Column("direction", sa.String(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint(
            "target_activity_id", "predictor_activity_id", "direction",
            name="uq_insight_rule",
        ),
    )


def downgrade() -> None:
    """Drop the insight_rules table."""
    op.drop_table("insight_rules")
