"""Populate the dev database with a month of fake entries for manual testing.

Not run in production or in migrations — this is throwaway dev data. Re-run
anytime; it only adds entries, so run against a fresh `alembic upgrade head`
database to avoid piling up duplicates across runs.

Usage: uv run python scripts/seed_fake_data.py
"""

import datetime
import random

from activity_tracker.db import make_engine, make_session_factory
from activity_tracker.models import Activity, Entry

random.seed(20260717)

DAYS = 30
# Probability an activity is checked on a given day, by name.
SCORED_ACTIVITY_CHANCE = 0.5
# A handful of days deliberately set up the "Did too much" -> next-day
# "Wanted to go back to bed" pattern, so /insights has real matches to show.
FORCED_PATTERN_DAYS_AGO = [3, 9, 16, 24]
# One "Did too much" day left without a follow-up, so the pattern isn't 100%.
FORCED_NON_MATCH_DAYS_AGO = [20]


def main() -> None:
    engine = make_engine()
    session_factory = make_session_factory(engine)

    with session_factory() as session:
        activities = session.query(Activity).all()
        scored = [a for a in activities if not a.category.is_status]
        did_too_much = next(a for a in activities if a.name == "Did too much")
        wanted_bed = next(a for a in activities if a.name == "Wanted to go back to bed")

        today = datetime.date.today()
        added = 0

        for days_ago in range(DAYS):
            day = today - datetime.timedelta(days=days_ago)

            for activity in scored:
                if random.random() < SCORED_ACTIVITY_CHANCE:
                    session.add(Entry(activity_id=activity.id, entry_date=day))
                    added += 1

        for days_ago in FORCED_PATTERN_DAYS_AGO + FORCED_NON_MATCH_DAYS_AGO:
            day = today - datetime.timedelta(days=days_ago)
            session.add(Entry(activity_id=did_too_much.id, entry_date=day))
            added += 1

        for days_ago in FORCED_PATTERN_DAYS_AGO:
            next_day = today - datetime.timedelta(days=days_ago - 1)
            session.add(Entry(activity_id=wanted_bed.id, entry_date=next_day))
            added += 1

        session.commit()
        print(f"Added {added} entries across the last {DAYS} days.")


if __name__ == "__main__":
    main()
