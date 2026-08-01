"""widen insight rule leg uniqueness to include negate

Revision ID: 58ec3977424f
Revises: c6ad8b177290
Create Date: 2026-08-01 00:00:01.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '58ec3977424f'
down_revision: Union[str, Sequence[str], None] = 'c6ad8b177290'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Widen the leg-uniqueness constraint from
    (insight_id, predictor_activity_id, direction) to
    (insight_id, predictor_activity_id, direction, negate) — "checked the
    day before" and "NOT checked the day before" are legitimately different
    legs now. No rows are touched; SQLite requires a table rebuild (batch
    mode) for a constraint-shape change."""
    with op.batch_alter_table("insight_rules", schema=None) as batch_op:
        batch_op.drop_constraint("uq_insight_rule_leg", type_="unique")
        batch_op.create_unique_constraint(
            "uq_insight_rule_leg",
            ["insight_id", "predictor_activity_id", "direction", "negate"],
        )


def downgrade() -> None:
    """Revert to the 3-column uniqueness constraint."""
    with op.batch_alter_table("insight_rules", schema=None) as batch_op:
        batch_op.drop_constraint("uq_insight_rule_leg", type_="unique")
        batch_op.create_unique_constraint(
            "uq_insight_rule_leg", ["insight_id", "predictor_activity_id", "direction"]
        )
