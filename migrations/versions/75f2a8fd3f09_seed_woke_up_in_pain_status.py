"""seed woke up in pain status

Revision ID: 75f2a8fd3f09
Revises: feac3f4dec06
Create Date: 2026-07-23 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '75f2a8fd3f09'
down_revision: Union[str, Sequence[str], None] = 'feac3f4dec06'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CATEGORY_NAME = "Status"

# (name, status_color) — appended after the existing status activities'
# sort_order (0-3), so this is additive and doesn't reorder existing rows.
ACTIVITIES = [
    ("Woke up in pain", "#5ca8ff"),
]

categories_table = sa.table(
    "categories",
    sa.column("id", sa.Integer),
    sa.column("name", sa.String),
)
activities_table = sa.table(
    "activities",
    sa.column("id", sa.Integer),
    sa.column("category_id", sa.Integer),
    sa.column("name", sa.String),
    sa.column("score", sa.Integer),
    sa.column("sort_order", sa.Integer),
    sa.column("is_active", sa.Boolean),
    sa.column("status_color", sa.String),
)


def upgrade() -> None:
    """Seed one more status activity onto the existing Status category."""
    conn = op.get_bind()

    category_id = conn.execute(
        sa.select(categories_table.c.id).where(categories_table.c.name == CATEGORY_NAME)
    ).scalar_one()

    for order, (name, color) in enumerate(ACTIVITIES, start=4):
        conn.execute(
            activities_table.insert().values(
                category_id=category_id,
                name=name,
                score=0,
                sort_order=order,
                is_active=True,
                status_color=color,
            )
        )


def downgrade() -> None:
    """Remove the new status activity."""
    conn = op.get_bind()
    activity_names = [name for name, _ in ACTIVITIES]
    conn.execute(
        activities_table.delete().where(activities_table.c.name.in_(activity_names))
    )
