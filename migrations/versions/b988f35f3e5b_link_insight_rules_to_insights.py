"""link insight_rules to insights

Revision ID: b988f35f3e5b
Revises: 08048d9fd64d
Create Date: 2026-07-31 01:00:01.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b988f35f3e5b'
down_revision: Union[str, Sequence[str], None] = '08048d9fd64d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add insight_rules.insight_id (nullable — backfilled by the next
    migration) and move the uniqueness constraint from
    (target_activity_id, predictor_activity_id, direction) to
    (insight_id, predictor_activity_id, direction), since dedup is now
    per-insight rather than per-target-activity. No rows are touched here —
    existing insight_rules rows and their columns are preserved as-is; only
    the constraint shape changes, which SQLite requires a table rebuild
    (batch mode) for.
    """
    with op.batch_alter_table("insight_rules", schema=None) as batch_op:
        batch_op.add_column(sa.Column("insight_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_insight_rules_insight_id", "insights", ["insight_id"], ["id"]
        )
        batch_op.drop_constraint("uq_insight_rule", type_="unique")
        batch_op.create_unique_constraint(
            "uq_insight_rule_leg", ["insight_id", "predictor_activity_id", "direction"]
        )


def downgrade() -> None:
    """Revert the constraint swap and drop insight_id."""
    with op.batch_alter_table("insight_rules", schema=None) as batch_op:
        batch_op.drop_constraint("uq_insight_rule_leg", type_="unique")
        batch_op.create_unique_constraint(
            "uq_insight_rule", ["target_activity_id", "predictor_activity_id", "direction"]
        )
        batch_op.drop_constraint("fk_insight_rules_insight_id", type_="foreignkey")
        batch_op.drop_column("insight_id")
