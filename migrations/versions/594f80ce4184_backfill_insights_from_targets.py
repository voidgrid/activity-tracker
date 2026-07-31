"""backfill insights from existing rule targets

Revision ID: 594f80ce4184
Revises: b988f35f3e5b
Create Date: 2026-07-31 01:00:02.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '594f80ce4184'
down_revision: Union[str, Sequence[str], None] = 'b988f35f3e5b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

activities_table = sa.table(
    "activities",
    sa.column("id", sa.Integer),
    sa.column("name", sa.String),
)
insights_table = sa.table(
    "insights",
    sa.column("id", sa.Integer),
    sa.column("name", sa.String),
    sa.column("focus_activity_id", sa.Integer),
    sa.column("sort_order", sa.Integer),
)
insight_rules_table = sa.table(
    "insight_rules",
    sa.column("id", sa.Integer),
    sa.column("insight_id", sa.Integer),
    sa.column("target_activity_id", sa.Integer),
)


def upgrade() -> None:
    """For each distinct target_activity_id already in insight_rules, create
    one Insight named after that activity (matching the pre-Insight card
    titles exactly, so this is a no-op visually until the user renames
    things) and point its rules at it."""
    conn = op.get_bind()

    target_ids = conn.execute(
        sa.select(insight_rules_table.c.target_activity_id).distinct()
    ).scalars().all()

    for order, target_id in enumerate(sorted(target_ids)):
        name = conn.execute(
            sa.select(activities_table.c.name).where(activities_table.c.id == target_id)
        ).scalar_one()

        result = conn.execute(
            insights_table.insert().values(
                name=name, focus_activity_id=target_id, sort_order=order
            )
        )
        insight_id = result.lastrowid

        conn.execute(
            insight_rules_table.update()
            .where(insight_rules_table.c.target_activity_id == target_id)
            .values(insight_id=insight_id)
        )


def downgrade() -> None:
    """Clear insight_id and remove the backfilled insights."""
    conn = op.get_bind()
    conn.execute(insight_rules_table.update().values(insight_id=None))
    conn.execute(insights_table.delete())
