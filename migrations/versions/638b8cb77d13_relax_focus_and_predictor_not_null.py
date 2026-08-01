"""relax focus/predictor/target activity columns to nullable

Revision ID: 638b8cb77d13
Revises: c9add793c809
Create Date: 2026-08-02 00:00:01.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '638b8cb77d13'
down_revision: Union[str, Sequence[str], None] = 'c9add793c809'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Relax insights.focus_activity_id and insight_rules.
    predictor_activity_id/target_activity_id to nullable — a category-based
    focus/predictor leaves them unset, and target_activity_id (already
    vestigial) has nothing sensible to mirror when the focus is a category.
    SQLite requires a table rebuild (batch mode) to change column
    nullability. No rows are touched — every existing row already has these
    columns populated, so nothing to backfill."""
    with op.batch_alter_table("insights", schema=None) as batch_op:
        batch_op.alter_column("focus_activity_id", existing_type=sa.Integer(), nullable=True)

    with op.batch_alter_table("insight_rules", schema=None) as batch_op:
        batch_op.alter_column("predictor_activity_id", existing_type=sa.Integer(), nullable=True)
        batch_op.alter_column("target_activity_id", existing_type=sa.Integer(), nullable=True)


def downgrade() -> None:
    """Revert to NOT NULL. Only safe if no category-targeted rows exist —
    matches this repo's general downgrade contract of reversing schema
    shape, not guaranteeing data survives a downgrade past features that
    used it."""
    with op.batch_alter_table("insight_rules", schema=None) as batch_op:
        batch_op.alter_column("target_activity_id", existing_type=sa.Integer(), nullable=False)
        batch_op.alter_column("predictor_activity_id", existing_type=sa.Integer(), nullable=False)

    with op.batch_alter_table("insights", schema=None) as batch_op:
        batch_op.alter_column("focus_activity_id", existing_type=sa.Integer(), nullable=False)
