"""seed edible and headache statuses

Revision ID: feac3f4dec06
Revises: 901c4196db7b
Create Date: 2026-07-20 12:00:40.234175

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'feac3f4dec06'
down_revision: Union[str, Sequence[str], None] = '901c4196db7b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CATEGORY_NAME = "Status"

# (name, status_color) — appended after the existing status activities'
# sort_order (0, 1), so this is additive and doesn't reorder existing rows.
ACTIVITIES = [
    ("Took Edible", "#42f587"),
    ("Headache", "#b4c45a"),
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
    """Seed two more status activities onto the existing Status category."""
    conn = op.get_bind()

    category_id = conn.execute(
        sa.select(categories_table.c.id).where(categories_table.c.name == CATEGORY_NAME)
    ).scalar_one()

    for order, (name, color) in enumerate(ACTIVITIES, start=2):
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
    """Remove the two new status activities."""
    conn = op.get_bind()
    activity_names = [name for name, _ in ACTIVITIES]
    conn.execute(
        activities_table.delete().where(activities_table.c.name.in_(activity_names))
    )
