"""seed status category

Revision ID: 901c4196db7b
Revises: 94555582a35e
Create Date: 2026-07-17 13:57:17.810401

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '901c4196db7b'
down_revision: Union[str, Sequence[str], None] = '94555582a35e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CATEGORY_NAME = "Status"
CATEGORY_SORT_ORDER = 3  # after Home, Exercise, Out of the House

# (name, status_color) — not part of the bar/score system, so these don't
# need to avoid yellow the way category bar colors do.
ACTIVITIES = [
    ("Wanted to go back to bed", "#80ffd9"),
    ("Did too much", "#ba6ffc"),
]

categories_table = sa.table(
    "categories",
    sa.column("id", sa.Integer),
    sa.column("name", sa.String),
    sa.column("sort_order", sa.Integer),
    sa.column("is_status", sa.Boolean),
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
    """Seed the Status category and its two status activities."""
    conn = op.get_bind()

    result = conn.execute(
        categories_table.insert()
        .values(name=CATEGORY_NAME, sort_order=CATEGORY_SORT_ORDER, is_status=True)
        .returning(categories_table.c.id)
    )
    category_id = result.scalar_one()

    for order, (name, color) in enumerate(ACTIVITIES):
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
    """Remove the Status category and its activities."""
    conn = op.get_bind()
    activity_names = [name for name, _ in ACTIVITIES]
    conn.execute(
        activities_table.delete().where(activities_table.c.name.in_(activity_names))
    )
    conn.execute(
        categories_table.delete().where(categories_table.c.name == CATEGORY_NAME)
    )
