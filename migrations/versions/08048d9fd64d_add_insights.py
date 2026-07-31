"""add insights

Revision ID: 08048d9fd64d
Revises: 15f481b4ec34
Create Date: 2026-07-31 01:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '08048d9fd64d'
down_revision: Union[str, Sequence[str], None] = '15f481b4ec34'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add the insights table: a user-named group of InsightRule legs, all
    compared against one focus activity's checked days."""
    op.create_table(
        "insights",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("focus_activity_id", sa.Integer(), sa.ForeignKey("activities.id"), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("name", name="uq_insight_name"),
    )


def downgrade() -> None:
    """Drop the insights table."""
    op.drop_table("insights")
