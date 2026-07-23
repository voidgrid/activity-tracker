import datetime

from activity_tracker.models import Entry
from activity_tracker.rollups import (
    PatternGridRow,
    aggregate_categories,
    get_day_status_colors,
    get_day_summary,
    get_pattern_grids,
    get_range_status_colors,
    get_range_summaries,
    get_status_previous_day_totals,
    get_status_streaks,
    get_status_weekday_frequency,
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


def test_status_category_excluded_from_summaries(db_session, seed_categories, seed_status_category):
    bed, did_too_much = seed_status_category.activities
    db_session.add(Entry(activity=bed, entry_date=DAY))
    db_session.commit()

    summary = get_day_summary(db_session, DAY)

    assert "Status" not in {cs.name for cs in summary.categories}
    assert summary.total_score == 0


def test_status_category_excluded_from_aggregate(db_session, seed_categories, seed_status_category):
    bed, did_too_much = seed_status_category.activities
    db_session.add(Entry(activity=bed, entry_date=DAY))
    db_session.commit()

    summaries = get_range_summaries(db_session, DAY, DAY)
    aggregated = aggregate_categories(summaries)

    assert "Status" not in {cs.name for cs in aggregated}


def test_get_day_status_colors_empty_when_nothing_checked(db_session, seed_status_category):
    assert get_day_status_colors(db_session, DAY) == []


def test_get_day_status_colors_single_activity(db_session, seed_status_category):
    bed, did_too_much = seed_status_category.activities
    db_session.add(Entry(activity=bed, entry_date=DAY))
    db_session.commit()

    assert get_day_status_colors(db_session, DAY) == ["#80ffd9"]


def test_get_day_status_colors_both_activities_in_sort_order(db_session, seed_status_category):
    bed, did_too_much = seed_status_category.activities
    # add in reverse sort order — result should still come back bed-then-did_too_much
    db_session.add_all(
        [
            Entry(activity=did_too_much, entry_date=DAY),
            Entry(activity=bed, entry_date=DAY),
        ]
    )
    db_session.commit()

    assert get_day_status_colors(db_session, DAY) == ["#80ffd9", "#ba6ffc"]


def test_get_range_status_colors_omits_days_with_nothing_checked(db_session, seed_status_category):
    bed, did_too_much = seed_status_category.activities
    db_session.add(Entry(activity=bed, entry_date=DAY))
    db_session.commit()

    other_day = DAY + datetime.timedelta(days=1)
    result = get_range_status_colors(db_session, DAY, other_day)

    assert result == {DAY: ["#80ffd9"]}


def test_get_pattern_grids_groups_by_lead_in_with_per_pair_columns(db_session, seed_status_category):
    bed, did_too_much = seed_status_category.activities
    day1 = datetime.date(2026, 7, 1)
    day2 = datetime.date(2026, 7, 5)  # did_too_much with no follow-up
    day3 = datetime.date(2026, 7, 10)
    db_session.add_all(
        [
            Entry(activity=did_too_much, entry_date=day1),
            Entry(activity=did_too_much, entry_date=day2),
            Entry(activity=did_too_much, entry_date=day3),
            Entry(activity=bed, entry_date=day1 + datetime.timedelta(days=1)),
            Entry(activity=bed, entry_date=day3 + datetime.timedelta(days=1)),
        ]
    )
    db_session.commit()

    [grid] = get_pattern_grids(
        db_session, [("Did too much", "Wanted to go back to bed")]
    )

    assert grid.lead_in_name == "Did too much"
    assert grid.follow_up_names == ["Wanted to go back to bed"]
    assert grid.rows == [
        PatternGridRow(day=day1, follow_up_days=[day1 + datetime.timedelta(days=1)]),
        PatternGridRow(day=day2, follow_up_days=[None]),
        PatternGridRow(day=day3, follow_up_days=[day3 + datetime.timedelta(days=1)]),
    ]


def test_get_pattern_grids_multiple_follow_ups_share_one_grid(db_session, seed_status_category):
    bed, did_too_much = seed_status_category.activities
    day = datetime.date(2026, 7, 1)
    db_session.add_all(
        [
            Entry(activity=did_too_much, entry_date=day),
            Entry(activity=bed, entry_date=day + datetime.timedelta(days=1)),
        ]
    )
    db_session.commit()

    grids = get_pattern_grids(
        db_session,
        [
            ("Did too much", "Wanted to go back to bed"),
            ("Did too much", "Headache"),
        ],
    )

    assert len(grids) == 1
    [grid] = grids
    assert grid.follow_up_names == ["Wanted to go back to bed", "Headache"]
    [row] = grid.rows
    assert row.follow_up_days == [day + datetime.timedelta(days=1), None]


def test_get_pattern_grids_omits_lead_in_with_no_checked_days(db_session, seed_status_category):
    assert get_pattern_grids(db_session, [("Did too much", "Wanted to go back to bed")]) == []


def test_get_pattern_grids_unknown_lead_in_name(db_session, seed_status_category):
    assert get_pattern_grids(db_session, [("Nonexistent", "Wanted to go back to bed")]) == []


def test_get_status_streaks_no_entries(db_session, seed_status_category):
    assert get_status_streaks(db_session) == []


def test_get_status_streaks_computes_runs_and_gaps(db_session, seed_status_category):
    _, did_too_much = seed_status_category.activities
    db_session.add_all(
        [
            Entry(activity=did_too_much, entry_date=datetime.date(2026, 7, 1)),
            Entry(activity=did_too_much, entry_date=datetime.date(2026, 7, 2)),
            Entry(activity=did_too_much, entry_date=datetime.date(2026, 7, 3)),
            Entry(activity=did_too_much, entry_date=datetime.date(2026, 7, 10)),
        ]
    )
    db_session.commit()

    [result] = get_status_streaks(db_session, today=datetime.date(2026, 7, 12))

    assert result.activity_name == "Did too much"
    assert result.total_checked_days == 4
    assert result.last_checked == datetime.date(2026, 7, 10)
    assert result.current_gap_days == 2
    assert result.current_run_days == 0
    assert result.longest_run_days == 3
    assert result.longest_gap_days == 6


def test_get_status_streaks_current_run_ending_today(db_session, seed_status_category):
    _, did_too_much = seed_status_category.activities
    db_session.add_all(
        [
            Entry(activity=did_too_much, entry_date=datetime.date(2026, 7, 11)),
            Entry(activity=did_too_much, entry_date=datetime.date(2026, 7, 12)),
        ]
    )
    db_session.commit()

    [result] = get_status_streaks(db_session, today=datetime.date(2026, 7, 12))

    assert result.current_gap_days == 0
    assert result.current_run_days == 2


def test_get_status_weekday_frequency_includes_activities_with_no_entries(
    db_session, seed_status_category
):
    results = get_status_weekday_frequency(db_session)

    assert [r.activity_name for r in results] == ["Wanted to go back to bed", "Did too much"]
    assert all(r.total == 0 for r in results)
    assert all(d.count == 0 for r in results for d in r.days)


def test_get_status_weekday_frequency_counts_by_weekday(db_session, seed_status_category):
    _, did_too_much = seed_status_category.activities
    db_session.add_all(
        [
            Entry(activity=did_too_much, entry_date=datetime.date(2026, 7, 1)),  # Wed
            Entry(activity=did_too_much, entry_date=datetime.date(2026, 7, 2)),  # Thu
            Entry(activity=did_too_much, entry_date=datetime.date(2026, 7, 3)),  # Fri
            Entry(activity=did_too_much, entry_date=datetime.date(2026, 7, 10)),  # Fri
        ]
    )
    db_session.commit()

    results = get_status_weekday_frequency(db_session, week_start=0)
    result = next(r for r in results if r.activity_name == "Did too much")

    assert result.color == "#ba6ffc"
    assert result.total == 4
    counts = {d.label: d.count for d in result.days}
    assert counts == {"Mon": 0, "Tue": 0, "Wed": 1, "Thu": 1, "Fri": 2, "Sat": 0, "Sun": 0}
    assert [d.label for d in result.days] == ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def test_get_status_previous_day_totals_no_entries(db_session, seed_status_category):
    assert get_status_previous_day_totals(db_session) == []


def test_get_status_previous_day_totals_uses_prior_day_score(
    db_session, seed_categories, seed_status_category
):
    morning_routine = seed_categories["home"].activities[0]
    _, did_too_much = seed_status_category.activities
    db_session.add_all(
        [
            Entry(activity=morning_routine, entry_date=DAY),
            Entry(activity=did_too_much, entry_date=DAY + datetime.timedelta(days=1)),
        ]
    )
    db_session.commit()

    [result] = get_status_previous_day_totals(db_session)

    assert result.activity_name == "Did too much"
    assert result.color == "#ba6ffc"
    [entry] = result.entries
    assert entry.day == DAY + datetime.timedelta(days=1)
    assert entry.previous_day_total == 1


def test_get_status_previous_day_totals_orders_entries_chronologically(
    db_session, seed_categories, seed_status_category
):
    morning_routine = seed_categories["home"].activities[0]
    _, did_too_much = seed_status_category.activities
    later_day = DAY + datetime.timedelta(days=5)
    db_session.add_all(
        [
            Entry(activity=morning_routine, entry_date=later_day - datetime.timedelta(days=1)),
            Entry(activity=did_too_much, entry_date=DAY),
            Entry(activity=did_too_much, entry_date=later_day),
        ]
    )
    db_session.commit()

    [result] = get_status_previous_day_totals(db_session)

    assert [e.day for e in result.entries] == [DAY, later_day]
    assert [e.previous_day_total for e in result.entries] == [0, 1]
