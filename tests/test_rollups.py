import datetime

from activity_tracker.models import Entry, Insight, InsightRule
from activity_tracker.rollups import (
    InsightGridCell,
    aggregate_categories,
    get_day_summary,
    get_insight_grids,
    get_range_summaries,
    get_status_streaks,
    get_window_insight_grids,
    total_score,
)


def _insight(name, focus, legs=(), sort_order=0):
    """legs: iterable of (predictor_activity, direction) or
    (predictor_activity, direction, negate) tuples."""
    insight = Insight(name=name, focus_activity_id=focus.id, sort_order=sort_order)
    for i, leg in enumerate(legs):
        predictor, direction, *rest = leg
        negate = rest[0] if rest else False
        insight.rules.append(
            InsightRule(
                target_activity_id=focus.id,
                predictor_activity_id=predictor.id,
                direction=direction,
                negate=negate,
                sort_order=i,
            )
        )
    return insight


def _all_insights(session):
    return session.query(Insight).order_by(Insight.sort_order).all()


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


def test_get_insight_grids_before_direction(db_session, seed_status_category):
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
            _insight("Did too much and bed", bed, [(did_too_much, "before")]),
        ]
    )
    db_session.commit()

    [grid] = get_insight_grids(db_session, _all_insights(db_session))

    assert grid.name == "Did too much and bed"
    assert grid.predictor_labels == ["Did too much (day before)"]
    assert [r.period_start for r in grid.rows] == [day1, day2, day3]
    [cell1], [cell2], [cell3] = (r.predictor_cells for r in grid.rows)
    assert cell1 == InsightGridCell(count=1, matched_day=day1 - datetime.timedelta(days=1), label=(day1 - datetime.timedelta(days=1)).strftime("%b %-d, %Y"))
    assert cell2 == InsightGridCell(count=0, matched_day=None, label=None)
    assert cell3.count == 1


def test_get_insight_grids_after_direction(db_session, seed_status_category):
    bed, did_too_much = seed_status_category.activities
    day = datetime.date(2026, 7, 2)
    db_session.add_all(
        [
            Entry(activity=bed, entry_date=day),
            Entry(activity=did_too_much, entry_date=day + datetime.timedelta(days=1)),
            _insight("Bed then did too much", bed, [(did_too_much, "after")]),
        ]
    )
    db_session.commit()

    [grid] = get_insight_grids(db_session, _all_insights(db_session))

    assert grid.predictor_labels == ["Did too much (day after)"]
    [row] = grid.rows
    [cell] = row.predictor_cells
    assert cell.count == 1
    assert cell.matched_day == day + datetime.timedelta(days=1)


def test_get_insight_grids_same_direction(db_session, seed_status_category):
    bed, did_too_much = seed_status_category.activities
    day = datetime.date(2026, 7, 2)
    db_session.add_all(
        [
            Entry(activity=bed, entry_date=day),
            Entry(activity=did_too_much, entry_date=day),
            _insight("Bed and did too much, same day", bed, [(did_too_much, "same")]),
        ]
    )
    db_session.commit()

    [grid] = get_insight_grids(db_session, _all_insights(db_session))

    assert grid.predictor_labels == ["Did too much (same day)"]
    [row] = grid.rows
    [cell] = row.predictor_cells
    assert cell.count == 1
    assert cell.matched_day == day


def test_get_insight_grids_negated_leg_matches_when_predictor_never_checked(
    db_session, seed_status_category
):
    bed, did_too_much = seed_status_category.activities
    day = datetime.date(2026, 7, 2)
    db_session.add_all(
        [
            Entry(activity=bed, entry_date=day),
            _insight("Bed without preceding did too much", bed, [(did_too_much, "before", True)]),
        ]
    )
    db_session.commit()

    [grid] = get_insight_grids(db_session, _all_insights(db_session))

    assert grid.predictor_labels == ["Did too much (not day before)"]
    [row] = grid.rows
    [cell] = row.predictor_cells
    assert cell.count == 1
    assert cell.matched_day == day - datetime.timedelta(days=1)


def test_get_insight_grids_negated_leg_does_not_match_when_predictor_checked(
    db_session, seed_status_category
):
    bed, did_too_much = seed_status_category.activities
    day = datetime.date(2026, 7, 2)
    db_session.add_all(
        [
            Entry(activity=bed, entry_date=day),
            Entry(activity=did_too_much, entry_date=day - datetime.timedelta(days=1)),
            _insight("Bed without preceding did too much", bed, [(did_too_much, "before", True)]),
        ]
    )
    db_session.commit()

    [grid] = get_insight_grids(db_session, _all_insights(db_session))

    [row] = grid.rows
    [cell] = row.predictor_cells
    assert cell.count == 0
    assert cell.matched_day is None


def test_get_insight_grids_every_leg_is_a_column(db_session, seed_status_category):
    bed, did_too_much = seed_status_category.activities
    day = datetime.date(2026, 7, 2)
    db_session.add_all(
        [
            Entry(activity=did_too_much, entry_date=day - datetime.timedelta(days=1)),
            Entry(activity=bed, entry_date=day),
            _insight("Bed causes", bed, [(did_too_much, "before"), (bed, "before")]),
        ]
    )
    db_session.commit()

    [grid] = get_insight_grids(db_session, _all_insights(db_session))

    assert grid.predictor_labels == ["Did too much (day before)", "Wanted to go back to bed (day before)"]
    [row] = grid.rows
    assert [c.count for c in row.predictor_cells] == [1, 0]


def test_get_insight_grids_produces_a_grid_for_insights_with_no_legs(db_session, seed_status_category):
    bed, _ = seed_status_category.activities
    db_session.add(_insight("Bare insight", bed))
    db_session.commit()

    [grid] = get_insight_grids(db_session, _all_insights(db_session))

    assert grid.name == "Bare insight"
    assert grid.predictor_labels == []


def test_get_insight_grids_category_focus_matches_any_activity_in_category(
    db_session, seed_categories, seed_status_category
):
    exercise = seed_categories["exercise"]
    walked_the_dog = exercise.activities[0]
    bed, did_too_much = seed_status_category.activities
    day = datetime.date(2026, 7, 2)
    insight = Insight(name="Exercised", focus_category_id=exercise.id)
    insight.rules.append(
        InsightRule(predictor_activity_id=did_too_much.id, direction="before")
    )
    db_session.add_all(
        [
            Entry(activity=walked_the_dog, entry_date=day),
            Entry(activity=did_too_much, entry_date=day - datetime.timedelta(days=1)),
            insight,
        ]
    )
    db_session.commit()

    [grid] = get_insight_grids(db_session, _all_insights(db_session))

    [row] = grid.rows
    assert row.period_start == day
    assert row.predictor_cells[0].count == 1


def test_get_insight_grids_category_predictor_matches_any_activity_in_category(
    db_session, seed_categories, seed_status_category
):
    exercise = seed_categories["exercise"]
    walked_the_dog = exercise.activities[0]
    bed, _ = seed_status_category.activities
    day = datetime.date(2026, 7, 2)
    insight = Insight(name="Bed after exercise", focus_activity_id=bed.id)
    insight.rules.append(
        InsightRule(predictor_category_id=exercise.id, direction="before")
    )
    db_session.add_all(
        [
            Entry(activity=bed, entry_date=day),
            Entry(activity=walked_the_dog, entry_date=day - datetime.timedelta(days=1)),
            insight,
        ]
    )
    db_session.commit()

    [grid] = get_insight_grids(db_session, _all_insights(db_session))

    assert grid.predictor_labels == ["Exercise (day before)"]
    [row] = grid.rows
    assert row.predictor_cells[0].count == 1


def test_get_insight_grids_negated_focus_rows_are_days_not_checked(
    db_session, seed_categories
):
    home = seed_categories["home"]
    morning_routine = home.activities[0]
    db_session.add_all(
        [
            Entry(activity=morning_routine, entry_date=datetime.date(2026, 7, 1)),
            Entry(activity=morning_routine, entry_date=datetime.date(2026, 7, 3)),
            Insight(name="Skipped morning routine", focus_activity_id=morning_routine.id, focus_negate=True),
        ]
    )
    db_session.commit()

    [grid] = get_insight_grids(db_session, _all_insights(db_session))

    # global entry range is 2026-07-01..today(mocked via db date is real today,
    # but only checked days are 07-01 and 07-03, so the complement within
    # that narrow range is just 07-02) — assert 07-02 is a row and the
    # checked days are not.
    row_days = {r.period_start for r in grid.rows}
    assert datetime.date(2026, 7, 2) in row_days
    assert datetime.date(2026, 7, 1) not in row_days
    assert datetime.date(2026, 7, 3) not in row_days


def test_get_insight_grids_negated_focus_with_no_entries_anywhere_is_empty(db_session, seed_categories):
    db_session.add(
        Insight(
            name="Nothing yet",
            focus_activity_id=seed_categories["home"].activities[0].id,
            focus_negate=True,
        )
    )
    db_session.commit()

    [grid] = get_insight_grids(db_session, _all_insights(db_session))

    assert grid.rows == []


def test_get_insight_grids_name_independent_of_focus_activity_name(db_session, seed_status_category):
    bed, did_too_much = seed_status_category.activities
    db_session.add(_insight("took edible -> bed", bed, [(did_too_much, "before")]))
    db_session.commit()

    [grid] = get_insight_grids(db_session, _all_insights(db_session))

    assert grid.name == "took edible -> bed"


def test_get_insight_grids_one_grid_per_insight_in_sort_order(db_session, seed_status_category):
    bed, did_too_much = seed_status_category.activities
    db_session.add_all(
        [
            _insight("Second", bed, [(did_too_much, "before")], sort_order=1),
            _insight("First", bed, [(did_too_much, "after")], sort_order=0),
        ]
    )
    db_session.commit()

    grids = get_insight_grids(db_session, _all_insights(db_session))

    assert [g.name for g in grids] == ["First", "Second"]


def test_get_insight_grids_week_granularity_counts_matching_days_in_the_week(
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
            _insight("My Insight", bed, [(did_too_much, "before")]),
        ]
    )
    db_session.commit()

    [grid] = get_insight_grids(
        db_session, _all_insights(db_session), granularity="week", week_start=0
    )

    assert len(grid.rows) == 1
    [row] = grid.rows
    assert row.period_start == datetime.date(2026, 6, 29)  # the Monday of that week
    [cell] = row.predictor_cells
    assert cell.count == 1
    assert cell.matched_day is None  # aggregated counts don't link to a single date


def test_get_insight_grids_month_granularity_counts_matching_days_in_the_month(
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
            _insight("My Insight", bed, [(did_too_much, "before")]),
        ]
    )
    db_session.commit()

    [grid] = get_insight_grids(db_session, _all_insights(db_session), granularity="month")

    assert len(grid.rows) == 1
    [row] = grid.rows
    assert row.period_start == datetime.date(2026, 7, 1)
    [cell] = row.predictor_cells
    assert cell.count == 2


def test_get_insight_grids_week_granularity_drops_weeks_with_no_correlation(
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
            _insight("My Insight", bed, [(did_too_much, "before")]),
        ]
    )
    db_session.commit()

    [grid] = get_insight_grids(db_session, _all_insights(db_session), granularity="week")

    assert len(grid.rows) == 1
    [row] = grid.rows
    assert row.period_start == datetime.date(2026, 6, 29)


def test_get_insight_grids_month_granularity_drops_months_with_no_correlation(
    db_session, seed_status_category
):
    bed, did_too_much = seed_status_category.activities
    unmatched_day = datetime.date(2026, 7, 10)
    db_session.add_all(
        [Entry(activity=bed, entry_date=unmatched_day), _insight("My Insight", bed, [(did_too_much, "before")])]
    )
    db_session.commit()

    [grid] = get_insight_grids(db_session, _all_insights(db_session), granularity="month")

    assert grid.rows == []


def test_get_insight_grids_day_granularity_keeps_unmatched_rows(db_session, seed_status_category):
    bed, did_too_much = seed_status_category.activities
    unmatched_day = datetime.date(2026, 7, 10)
    db_session.add_all(
        [Entry(activity=bed, entry_date=unmatched_day), _insight("My Insight", bed, [(did_too_much, "before")])]
    )
    db_session.commit()

    [grid] = get_insight_grids(db_session, _all_insights(db_session), granularity="day")

    assert len(grid.rows) == 1
    [row] = grid.rows
    assert row.predictor_cells[0].count == 0


def test_get_insight_grids_day_granularity_trailing_week_score_columns(
    db_session, seed_categories
):
    morning = seed_categories["home"].activities[0]  # score 1
    dog = seed_categories["exercise"].activities[0]  # score 2
    focus_day = datetime.date(2026, 7, 20)
    db_session.add_all(
        [
            Entry(activity=morning, entry_date=focus_day),  # the focus check itself
            Entry(activity=morning, entry_date=focus_day - datetime.timedelta(days=2)),
            Entry(activity=dog, entry_date=focus_day - datetime.timedelta(days=3)),
            Entry(activity=morning, entry_date=focus_day - datetime.timedelta(days=8)),  # outside window
            _insight("Morning check", morning),
        ]
    )
    db_session.commit()

    [grid] = get_insight_grids(db_session, _all_insights(db_session), granularity="day")

    row = next(r for r in grid.rows if r.period_start == focus_day)
    assert row.prev_week_total == 3  # morning(1) on -2 + dog(2) on -3
    assert row.prev_week_focus == 1  # only morning on -2


def test_get_insight_grids_trailing_week_score_columns_none_off_day_granularity(
    db_session, seed_categories
):
    morning = seed_categories["home"].activities[0]
    dog = seed_categories["exercise"].activities[0]
    day = datetime.date(2026, 7, 20)
    db_session.add_all(
        [
            Entry(activity=morning, entry_date=day),
            Entry(activity=dog, entry_date=day),
            _insight("Morning check", morning, [(dog, "same")]),
        ]
    )
    db_session.commit()

    [grid] = get_insight_grids(
        db_session, _all_insights(db_session), granularity="week"
    )

    [row] = grid.rows
    assert row.prev_week_total is None
    assert row.prev_week_focus is None


def _score_insight(name, focus, *legs, sort_order=0):
    """legs: (direction, category_id_or_None) tuples for score predictors."""
    insight = Insight(name=name, focus_activity_id=focus.id, sort_order=sort_order)
    for i, (direction, category_id) in enumerate(legs):
        insight.rules.append(
            InsightRule(
                target_activity_id=focus.id,
                predictor_score=True,
                predictor_category_id=category_id,
                direction=direction,
                sort_order=i,
            )
        )
    return insight


def test_get_insight_grids_total_score_leg_day_granularity(
    db_session, seed_categories, seed_status_category
):
    bed = seed_status_category.activities[0]
    morning = seed_categories["home"].activities[0]  # score 1
    dog = seed_categories["exercise"].activities[0]  # score 2
    day = datetime.date(2026, 7, 10)
    db_session.add_all(
        [
            Entry(activity=bed, entry_date=day),
            Entry(activity=morning, entry_date=day - datetime.timedelta(days=1)),
            Entry(activity=dog, entry_date=day - datetime.timedelta(days=1)),
            _score_insight("Bed vs prior-day activity", bed, ("before", None)),
        ]
    )
    db_session.commit()

    [grid] = get_insight_grids(db_session, _all_insights(db_session), granularity="day")

    assert grid.predictor_labels == ["Total activity score (day before)"]
    [row] = grid.rows
    [cell] = row.predictor_cells
    assert cell.is_score is True
    assert cell.score == 3
    assert cell.count == 0  # never keeps a week/month row on its own
    assert cell.matched_day == day - datetime.timedelta(days=1)


def test_get_insight_grids_category_score_leg_only_counts_that_category(
    db_session, seed_categories, seed_status_category
):
    bed = seed_status_category.activities[0]
    morning = seed_categories["home"].activities[0]  # Home, score 1
    dog = seed_categories["exercise"].activities[0]  # Exercise, score 2
    day = datetime.date(2026, 7, 10)
    db_session.add_all(
        [
            Entry(activity=bed, entry_date=day),
            Entry(activity=morning, entry_date=day),
            Entry(activity=dog, entry_date=day),
            _score_insight(
                "Bed vs same-day exercise", bed, ("same", seed_categories["exercise"].id)
            ),
        ]
    )
    db_session.commit()

    [grid] = get_insight_grids(db_session, _all_insights(db_session), granularity="day")

    assert grid.predictor_labels == ["Exercise score (same day)"]
    [cell] = grid.rows[0].predictor_cells
    assert cell.score == 2  # dog only, not the Home check


def test_get_insight_grids_score_only_insight_has_no_week_rows(
    db_session, seed_categories, seed_status_category
):
    bed = seed_status_category.activities[0]
    dog = seed_categories["exercise"].activities[0]
    monday = datetime.date(2026, 7, 6)
    db_session.add_all(
        [
            Entry(activity=bed, entry_date=monday),
            Entry(activity=bed, entry_date=monday + datetime.timedelta(days=2)),
            Entry(activity=dog, entry_date=monday - datetime.timedelta(days=1)),
            _score_insight("Bed vs prior activity", bed, ("before", None)),
        ]
    )
    db_session.commit()

    [grid] = get_insight_grids(db_session, _all_insights(db_session), granularity="week")

    assert grid.rows == []  # a score leg never keeps a week row on its own


def test_get_insight_grids_score_leg_week_sums_across_focus_days(
    db_session, seed_categories, seed_status_category
):
    bed, did_too_much = seed_status_category.activities
    dog = seed_categories["exercise"].activities[0]  # score 2
    monday = datetime.date(2026, 7, 6)
    d1 = monday
    d2 = monday + datetime.timedelta(days=2)
    db_session.add_all(
        [
            Entry(activity=bed, entry_date=d1),
            Entry(activity=bed, entry_date=d2),
            # a same-day check leg so the week row is kept
            Entry(activity=did_too_much, entry_date=d1),
            Entry(activity=did_too_much, entry_date=d2),
            # dog on the day before each focus day: 2 + 2
            Entry(activity=dog, entry_date=d1 - datetime.timedelta(days=1)),
            Entry(activity=dog, entry_date=d2 - datetime.timedelta(days=1)),
        ]
    )
    insight = _score_insight("Bed week", bed, ("before", None))
    insight.rules.append(
        InsightRule(
            target_activity_id=bed.id,
            predictor_activity_id=did_too_much.id,
            direction="same",
            sort_order=1,
        )
    )
    db_session.add(insight)
    db_session.commit()

    [grid] = get_insight_grids(db_session, _all_insights(db_session), granularity="week")

    [row] = grid.rows
    score_cell, check_cell = row.predictor_cells
    assert score_cell.is_score is True
    assert score_cell.score == 4  # 2 + 2 across both focus days
    assert score_cell.matched_day is None  # no single date at week granularity
    assert check_cell.count == 2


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




def _window_insight(name, window_days, symptoms, categories=(), sort_order=0):
    return Insight(
        name=name,
        window_days=window_days,
        sort_order=sort_order,
        symptom_activities=list(symptoms),
        window_categories=list(categories),
    )


def test_get_window_insight_grids_totals_days_strictly_before_symptom(
    db_session, seed_categories, seed_status_category
):
    morning_routine = seed_categories["home"].activities[0]  # score 1
    walked_the_dog = seed_categories["exercise"].activities[0]  # score 2
    bed, _ = seed_status_category.activities

    db_session.add_all(
        [
            Entry(activity=bed, entry_date=DAY),  # symptom on Jul 17
            Entry(activity=morning_routine, entry_date=DAY - datetime.timedelta(days=4)),  # out of window
            Entry(activity=morning_routine, entry_date=DAY - datetime.timedelta(days=2)),  # Jul 15
            Entry(activity=walked_the_dog, entry_date=DAY - datetime.timedelta(days=1)),  # Jul 16
            Entry(activity=walked_the_dog, entry_date=DAY),  # symptom day itself, must be excluded
            _window_insight("Bed vs prior activity", 3, [bed]),
        ]
    )
    db_session.commit()

    [grid] = get_window_insight_grids(db_session, _all_insights(db_session))

    assert grid.day_offsets == [-3, -2, -1]
    assert len(grid.blocks) == 1
    block = grid.blocks[0]
    assert block.label == "All activity"
    [row] = block.rows
    assert row.symptom_day == DAY
    assert [c.score for c in row.day_cells] == [0, 1, 2]  # Jul 14, 15, 16
    assert row.total == 3


def test_get_window_insight_grids_one_block_per_selected_category(
    db_session, seed_categories, seed_status_category
):
    morning_routine = seed_categories["home"].activities[0]  # Home, score 1
    walked_the_dog = seed_categories["exercise"].activities[0]  # Exercise, score 2
    bed, _ = seed_status_category.activities

    db_session.add_all(
        [
            Entry(activity=bed, entry_date=DAY),
            Entry(activity=morning_routine, entry_date=DAY - datetime.timedelta(days=2)),
            Entry(activity=walked_the_dog, entry_date=DAY - datetime.timedelta(days=1)),
            _window_insight(
                "Bed by category",
                3,
                [bed],
                [seed_categories["exercise"], seed_categories["home"]],
            ),
        ]
    )
    db_session.commit()

    [grid] = get_window_insight_grids(db_session, _all_insights(db_session))

    # Blocks always follow category sort_order, not selection order.
    assert [b.label for b in grid.blocks] == ["Home", "Exercise"]
    home_row = grid.blocks[0].rows[0]
    exercise_row = grid.blocks[1].rows[0]
    assert [c.score for c in home_row.day_cells] == [0, 1, 0]
    assert home_row.total == 1
    assert [c.score for c in exercise_row.day_cells] == [0, 0, 2]
    assert exercise_row.total == 2


def test_get_window_insight_grids_no_symptoms_still_produces_a_grid(
    db_session, seed_categories, seed_status_category
):
    db_session.add(_window_insight("Empty window insight", 5, []))
    db_session.commit()

    [grid] = get_window_insight_grids(db_session, _all_insights(db_session))

    assert grid.has_symptoms is False
    assert grid.blocks[0].rows == []
