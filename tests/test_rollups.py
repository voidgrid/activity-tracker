import datetime

from activity_tracker.models import Entry
from activity_tracker.rollups import (
    SymptomGridCell,
    aggregate_categories,
    get_day_status_colors,
    get_day_summary,
    get_range_status_colors,
    get_range_summaries,
    get_status_streaks,
    get_symptom_grids,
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


def test_get_symptom_grids_cross_product_of_symptoms_and_actions(db_session, seed_status_category):
    bed, did_too_much = seed_status_category.activities
    day1 = datetime.date(2026, 7, 2)
    day2 = datetime.date(2026, 7, 6)  # bed with no preceding did_too_much
    day3 = datetime.date(2026, 7, 11)
    db_session.add_all(
        [
            Entry(activity=did_too_much, entry_date=day1 - datetime.timedelta(days=1)),
            Entry(activity=did_too_much, entry_date=day3 - datetime.timedelta(days=1)),
            Entry(activity=bed, entry_date=day1),
            Entry(activity=bed, entry_date=day2),
            Entry(activity=bed, entry_date=day3),
        ]
    )
    db_session.commit()

    [grid] = get_symptom_grids(
        db_session, ["Wanted to go back to bed"], ["Did too much"]
    )

    assert grid.symptom_name == "Wanted to go back to bed"
    assert grid.action_names == ["Did too much"]
    assert [r.period_start for r in grid.rows] == [day1, day2, day3]
    [cell1], [cell2], [cell3] = (r.action_cells for r in grid.rows)
    assert cell1 == SymptomGridCell(count=1, matched_day=day1 - datetime.timedelta(days=1), label=(day1 - datetime.timedelta(days=1)).strftime("%b %-d, %Y"))
    assert cell2 == SymptomGridCell(count=0, matched_day=None, label=None)
    assert cell3.count == 1


def test_get_symptom_grids_every_action_is_a_column_on_every_symptom(db_session, seed_status_category):
    bed, did_too_much = seed_status_category.activities
    day = datetime.date(2026, 7, 2)
    db_session.add_all(
        [
            Entry(activity=did_too_much, entry_date=day - datetime.timedelta(days=1)),
            Entry(activity=bed, entry_date=day),
        ]
    )
    db_session.commit()

    grids = get_symptom_grids(
        db_session,
        ["Wanted to go back to bed", "Headache"],
        ["Did too much", "Took Edible"],
    )

    assert [g.symptom_name for g in grids] == ["Wanted to go back to bed", "Headache"]
    assert all(g.action_names == ["Did too much", "Took Edible"] for g in grids)
    [row] = grids[0].rows
    assert [c.count for c in row.action_cells] == [1, 0]


def test_get_symptom_grids_always_includes_every_symptom(db_session, seed_status_category):
    grids = get_symptom_grids(db_session, ["Wanted to go back to bed", "Did too much"], ["Took Edible"])

    assert [g.symptom_name for g in grids] == ["Wanted to go back to bed", "Did too much"]
    assert all(g.rows == [] for g in grids)


def test_get_symptom_grids_previous_day_total_uses_scored_categories(
    db_session, seed_categories, seed_status_category
):
    morning_routine = seed_categories["home"].activities[0]
    bed, did_too_much = seed_status_category.activities
    day = datetime.date(2026, 7, 2)
    db_session.add_all(
        [
            Entry(activity=morning_routine, entry_date=day - datetime.timedelta(days=1)),
            Entry(activity=bed, entry_date=day),
        ]
    )
    db_session.commit()

    [grid] = get_symptom_grids(db_session, ["Wanted to go back to bed"], ["Did too much"])

    [row] = grid.rows
    assert row.previous_day_total == 1


def test_get_symptom_grids_week_granularity_counts_matching_days_in_the_week(
    db_session, seed_status_category
):
    bed, did_too_much = seed_status_category.activities
    # Both Wed 2026-07-01 and Fri 2026-07-03 fall in the same Monday-start week.
    day1 = datetime.date(2026, 7, 1)
    day2 = datetime.date(2026, 7, 3)
    db_session.add_all(
        [
            Entry(activity=bed, entry_date=day1),
            Entry(activity=bed, entry_date=day2),
            # the day before day1 — matches; nothing the day before day2
            Entry(activity=did_too_much, entry_date=day1 - datetime.timedelta(days=1)),
            # outside the week entirely — must not count
            Entry(activity=did_too_much, entry_date=datetime.date(2026, 6, 20)),
        ]
    )
    db_session.commit()

    [grid] = get_symptom_grids(
        db_session, ["Wanted to go back to bed"], ["Did too much"], granularity="week", week_start=0
    )

    assert len(grid.rows) == 1
    [row] = grid.rows
    assert row.period_start == datetime.date(2026, 6, 29)  # the Monday of that week
    assert row.previous_day_total is None
    [cell] = row.action_cells
    assert cell.count == 1
    assert cell.matched_day is None  # aggregated counts don't link to a single date


def test_get_symptom_grids_month_granularity_counts_matching_days_in_the_month(
    db_session, seed_status_category
):
    bed, did_too_much = seed_status_category.activities
    day1 = datetime.date(2026, 7, 5)
    day2 = datetime.date(2026, 7, 20)
    db_session.add_all(
        [
            Entry(activity=bed, entry_date=day1),
            Entry(activity=bed, entry_date=day2),
            Entry(activity=did_too_much, entry_date=day1 - datetime.timedelta(days=1)),
            Entry(activity=did_too_much, entry_date=day2 - datetime.timedelta(days=1)),
            # previous month — must not count under the new "literal day
            # before" rule, unlike the old "anywhere in the previous period" one
            Entry(activity=did_too_much, entry_date=datetime.date(2026, 6, 15)),
        ]
    )
    db_session.commit()

    [grid] = get_symptom_grids(
        db_session, ["Wanted to go back to bed"], ["Did too much"], granularity="month"
    )

    assert len(grid.rows) == 1
    [row] = grid.rows
    assert row.period_start == datetime.date(2026, 7, 1)
    assert row.previous_day_total is None
    [cell] = row.action_cells
    assert cell.count == 2


def test_get_symptom_grids_week_granularity_drops_weeks_with_no_correlation(
    db_session, seed_status_category
):
    bed, did_too_much = seed_status_category.activities
    matched_week_day = datetime.date(2026, 7, 1)  # Wed
    unmatched_week_day = datetime.date(2026, 7, 15)  # a different week, no preceding action
    db_session.add_all(
        [
            Entry(activity=bed, entry_date=matched_week_day),
            Entry(activity=bed, entry_date=unmatched_week_day),
            Entry(activity=did_too_much, entry_date=matched_week_day - datetime.timedelta(days=1)),
        ]
    )
    db_session.commit()

    [grid] = get_symptom_grids(
        db_session, ["Wanted to go back to bed"], ["Did too much"], granularity="week"
    )

    assert len(grid.rows) == 1
    [row] = grid.rows
    assert row.period_start == datetime.date(2026, 6, 29)


def test_get_symptom_grids_month_granularity_drops_months_with_no_correlation(
    db_session, seed_status_category
):
    bed, did_too_much = seed_status_category.activities
    unmatched_day = datetime.date(2026, 7, 10)
    db_session.add(Entry(activity=bed, entry_date=unmatched_day))
    db_session.commit()

    [grid] = get_symptom_grids(
        db_session, ["Wanted to go back to bed"], ["Did too much"], granularity="month"
    )

    assert grid.rows == []


def test_get_symptom_grids_day_granularity_keeps_unmatched_rows(db_session, seed_status_category):
    bed, did_too_much = seed_status_category.activities
    unmatched_day = datetime.date(2026, 7, 10)
    db_session.add(Entry(activity=bed, entry_date=unmatched_day))
    db_session.commit()

    [grid] = get_symptom_grids(
        db_session, ["Wanted to go back to bed"], ["Did too much"], granularity="day"
    )

    assert len(grid.rows) == 1
    [row] = grid.rows
    assert row.action_cells[0].count == 0


def test_get_status_streaks_includes_every_status_activity_even_unchecked(
    db_session, seed_status_category
):
    results = get_status_streaks(db_session)

    assert [r.activity_name for r in results] == ["Wanted to go back to bed", "Did too much"]
    assert all(r.total_checked_days == 0 for r in results)
    assert all(r.last_checked is None for r in results)
    assert all(r.current_gap_days is None for r in results)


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

    results = get_status_streaks(db_session, today=datetime.date(2026, 7, 12))
    result = next(r for r in results if r.activity_name == "Did too much")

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

    results = get_status_streaks(db_session, today=datetime.date(2026, 7, 12))
    result = next(r for r in results if r.activity_name == "Did too much")

    assert result.current_gap_days == 0
    assert result.current_run_days == 2


