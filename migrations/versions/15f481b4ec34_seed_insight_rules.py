"""seed insight rules

Revision ID: 15f481b4ec34
Revises: f60422128b72
Create Date: 2026-07-31 00:00:01.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '15f481b4ec34'
down_revision: Union[str, Sequence[str], None] = 'f60422128b72'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Recreates the pre-InsightRule hardcoded INSIGHT_ACTIONS x INSIGHT_SYMPTOMS
# cross product (direction "before") so existing insights output is
# unchanged immediately after upgrade.
PREDICTORS = ["Did too much", "Took Edible", "Took a nap"]
TARGETS = ["Wanted to go back to bed", "Headache", "Woke up in pain"]

activities_table = sa.table(
    "activities",
    sa.column("id", sa.Integer),
    sa.column("name", sa.String),
)
insight_rules_table = sa.table(
    "insight_rules",
    sa.column("id", sa.Integer),
    sa.column("target_activity_id", sa.Integer),
    sa.column("predictor_activity_id", sa.Integer),
    sa.column("direction", sa.String),
    sa.column("sort_order", sa.Integer),
)


def upgrade() -> None:
    """Seed the before-direction cross product of the old hardcoded lists."""
    conn = op.get_bind()

    def activity_id(name: str) -> int:
        return conn.execute(
            sa.select(activities_table.c.id).where(activities_table.c.name == name)
        ).scalar_one()

    order = 0
    for target_name in TARGETS:
        target_id = activity_id(target_name)
        for predictor_name in PREDICTORS:
            conn.execute(
                insight_rules_table.insert().values(
                    target_activity_id=target_id,
                    predictor_activity_id=activity_id(predictor_name),
                    direction="before",
                    sort_order=order,
                )
            )
            order += 1


def downgrade() -> None:
    """Remove the seeded rules."""
    conn = op.get_bind()
    target_ids = conn.execute(
        sa.select(activities_table.c.id).where(activities_table.c.name.in_(TARGETS))
    ).scalars().all()
    conn.execute(
        insight_rules_table.delete().where(
            insight_rules_table.c.target_activity_id.in_(target_ids),
            insight_rules_table.c.direction == "before",
        )
    )
