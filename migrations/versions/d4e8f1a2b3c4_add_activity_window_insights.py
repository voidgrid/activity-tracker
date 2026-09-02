"""add activity window insights

Revision ID: d4e8f1a2b3c4
Revises: 638b8cb77d13
Create Date: 2026-09-01 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd4e8f1a2b3c4'
down_revision: Union[str, Sequence[str], None] = '638b8cb77d13'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Additive only: add insights.window_days (nullable — NULL keeps an
    insight leg-based, exactly as before) plus two association tables for
    "activity window" insights. Nothing on existing rows is touched."""
    op.add_column("insights", sa.Column("window_days", sa.Integer(), nullable=True))
    op.create_table(
        "insight_symptoms",
        sa.Column("insight_id", sa.Integer(), sa.ForeignKey("insights.id"), primary_key=True),
        sa.Column("activity_id", sa.Integer(), sa.ForeignKey("activities.id"), primary_key=True),
    )
    op.create_table(
        "insight_window_categories",
        sa.Column("insight_id", sa.Integer(), sa.ForeignKey("insights.id"), primary_key=True),
        sa.Column("category_id", sa.Integer(), sa.ForeignKey("categories.id"), primary_key=True),
    )


def downgrade() -> None:
    op.drop_table("insight_window_categories")
    op.drop_table("insight_symptoms")
    op.drop_column("insights", "window_days")
