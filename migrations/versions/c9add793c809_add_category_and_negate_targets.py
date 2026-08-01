"""add category focus/predictor and focus_negate

Revision ID: c9add793c809
Revises: 58ec3977424f
Create Date: 2026-08-02 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c9add793c809'
down_revision: Union[str, Sequence[str], None] = '58ec3977424f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add nullable category-target columns so an insight's focus (and a
    leg's predictor) can be a whole category ("any activity in this
    category checked") instead of a single activity, plus focus_negate for
    "days the focus was NOT checked". Existing rows are unaffected — all
    stay activity-targeted with focus_negate false. Adding a column with a
    foreign key requires batch mode on SQLite (a plain add_column can't
    ALTER in the constraint)."""
    with op.batch_alter_table("insights", schema=None) as batch_op:
        batch_op.add_column(sa.Column('focus_category_id', sa.Integer(), nullable=True))
        batch_op.add_column(
            sa.Column('focus_negate', sa.Boolean(), nullable=False, server_default=sa.false())
        )
        batch_op.create_foreign_key(
            "fk_insights_focus_category_id", "categories", ["focus_category_id"], ["id"]
        )

    with op.batch_alter_table("insight_rules", schema=None) as batch_op:
        batch_op.add_column(sa.Column('predictor_category_id', sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_insight_rules_predictor_category_id", "categories", ["predictor_category_id"], ["id"]
        )


def downgrade() -> None:
    """Drop the new columns."""
    with op.batch_alter_table("insight_rules", schema=None) as batch_op:
        batch_op.drop_constraint("fk_insight_rules_predictor_category_id", type_="foreignkey")
        batch_op.drop_column('predictor_category_id')

    with op.batch_alter_table("insights", schema=None) as batch_op:
        batch_op.drop_constraint("fk_insights_focus_category_id", type_="foreignkey")
        batch_op.drop_column('focus_negate')
        batch_op.drop_column('focus_category_id')
