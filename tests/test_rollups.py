import datetime

from activity_tracker.models import Entry
from activity_tracker.rollups import (
    aggregate_categories,
    get_day_summary,
    get_range_summaries,
    total_score,
)

DAY = datetime.date(2026, 7, 17)


def test_day_summary_zero_fills_categories_with_no_entries(db_session, seed_categories):
    summary = get_day_summary(db_session, DAY)

    assert summary.total_score == 0
    assert {cs.name for cs in summary.categories} == {"Home", "Exercise"}
    assert all(cs.score == 0 for cs in summary.categories)


def test_day_summary_sums_scores_by_category(db_session, seed_categories):
    morning_routine = seed_categories["home"].activities[0]
    walked_the_dog = seed_categories["exercise"].activities[0]
    db_session.add_all(
        [
            Entry(activity=morning_routine, entry_date=DAY),
            Entry(activity=walked_the_dog, entry_date=DAY),
        ]
    )
    db_session.commit()

    summary = get_day_summary(db_session, DAY)

    assert summary.total_score == 3
    scores = {cs.name: cs.score for cs in summary.categories}
    assert scores == {"Home": 1, "Exercise": 2}


def test_range_summaries_and_total_score(db_session, seed_categories):
    morning_routine = seed_categories["home"].activities[0]
    db_session.add(Entry(activity=morning_routine, entry_date=DAY))
    db_session.commit()

    start = DAY - datetime.timedelta(days=1)
    end = DAY + datetime.timedelta(days=1)
    summaries = get_range_summaries(db_session, start, end)

    assert len(summaries) == 3
    assert [s.day for s in summaries] == [start, DAY, DAY + datetime.timedelta(days=1)]
    assert total_score(summaries) == 1


def test_aggregate_categories_sums_across_days(db_session, seed_categories):
    morning_routine = seed_categories["home"].activities[0]
    walked_the_dog = seed_categories["exercise"].activities[0]
    other_day = DAY + datetime.timedelta(days=1)
    db_session.add_all(
        [
            Entry(activity=morning_routine, entry_date=DAY),
            Entry(activity=morning_routine, entry_date=other_day),
            Entry(activity=walked_the_dog, entry_date=other_day),
        ]
    )
    db_session.commit()

    summaries = get_range_summaries(db_session, DAY, other_day)
    aggregated = aggregate_categories(summaries)

    scores = {cs.name: cs.score for cs in aggregated}
    assert scores == {"Home": 2, "Exercise": 2}
