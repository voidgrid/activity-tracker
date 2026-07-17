"""seed categories and activities

Revision ID: fc6f04953b65
Revises: c04310c26845
Create Date: 2026-07-17 11:57:30.765567

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'fc6f04953b65'
down_revision: Union[str, Sequence[str], None] = 'c04310c26845'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Mirrors README.md "Categories and Activities" section.
CATEGORIES = [
    {
        "name": "Home",
        "activities": [
            ("Morning Routine", 1),
            ("Made Myself Food", 1),
            ("Washed the Dishes", 1),
            ("Other Housework", 1),
            ("Other Activities", 1),
        ],
    },
    {
        "name": "Exercise",
        "activities": [
            ("Mila Workout", 1),
            ("Went to the Gym", 2),
            ("Walked the Dog", 2),
        ],
    },
    {
        "name": "Out of the House",
        "activities": [
            ("Short Trip (Church or Appointment)", 1),
            ("Medium Trip (Mall or Errands)", 2),
            ("Long Trip (All Day)", 3),
        ],
    },
]

categories_table = sa.table(
    "categories",
    sa.column("id", sa.Integer),
    sa.column("name", sa.String),
    sa.column("sort_order", sa.Integer),
)
activities_table = sa.table(
    "activities",
    sa.column("id", sa.Integer),
    sa.column("category_id", sa.Integer),
    sa.column("name", sa.String),
    sa.column("score", sa.Integer),
    sa.column("sort_order", sa.Integer),
    sa.column("is_active", sa.Boolean),
)


def upgrade() -> None:
    """Seed the initial categories and activities."""
    conn = op.get_bind()

    for category_order, category in enumerate(CATEGORIES):
        result = conn.execute(
            categories_table.insert()
            .values(name=category["name"], sort_order=category_order)
            .returning(categories_table.c.id)
        )
        category_id = result.scalar_one()

        for activity_order, (name, score) in enumerate(category["activities"]):
            conn.execute(
                activities_table.insert().values(
                    category_id=category_id,
                    name=name,
                    score=score,
                    sort_order=activity_order,
                    is_active=True,
                )
            )


def downgrade() -> None:
    """Remove the seeded categories and activities."""
    conn = op.get_bind()
    # Delete activities first — no cascade is configured on the FK.
    activity_names = [name for c in CATEGORIES for name, _ in c["activities"]]
    conn.execute(
        activities_table.delete().where(activities_table.c.name.in_(activity_names))
    )
    category_names = [c["name"] for c in CATEGORIES]
    conn.execute(
        categories_table.delete().where(categories_table.c.name.in_(category_names))
    )
