import calendar
import datetime

from activity_tracker.db import make_session_factory
from activity_tracker.models import Activity, Entry, Insight, InsightRule

DAY = datetime.date(2026, 7, 17)  # a Friday


def _add_insight(engine, name, focus, legs=()):
    """legs: iterable of (predictor_activity, direction) tuples. Returns the new insight's id."""
    with make_session_factory(engine)() as session:
        insight = Insight(name=name, focus_activity_id=focus.id)
        for predictor, direction in legs:
            insight.rules.append(
                InsightRule(
                    target_activity_id=focus.id,
                    predictor_activity_id=predictor.id,
                    direction=direction,
                )
            )
        session.add(insight)
        session.commit()
        return insight.id


def test_entry_view_renders_activities(client, seed_categories):
    response = client.get(f"/entry/{DAY.isoformat()}")

    assert response.status_code == 200
    assert b"Morning Routine" in response.data
    assert b"Walked the Dog" in response.data
    assert b"Total: 0" in response.data


def test_entry_view_bad_date_is_404(client, seed_categories):
    response = client.get("/entry/not-a-date")

    assert response.status_code == 404


def test_day_view_renders_calendar_bars_and_entry_checklist(client, seed_categories):
    response = client.get(f"/day/{DAY.isoformat()}")

    assert response.status_code == 200
    assert b"Home" in response.data
    assert b"Exercise" in response.data
    assert b"Total: 0" in response.data
    # the day view now also shows the entry checklist below the calendar bars
    assert b"Morning Routine" in response.data
    assert b'type="checkbox"' in response.data


def test_day_view_bad_date_is_404(client, seed_categories):
    response = client.get("/day/not-a-date")

    assert response.status_code == 404


def test_toggle_activity_creates_and_removes_entry(client, engine, seed_categories):
    activity_id = seed_categories["home"].activities[0].id
    toggle_url = f"/entry/{DAY.isoformat()}/activities/{activity_id}/toggle"
    session_factory = make_session_factory(engine)

    response = client.post(toggle_url)
    assert response.status_code == 200
    assert b"Total: 1" in response.data
    with session_factory() as session:
        assert session.query(Entry).filter_by(activity_id=activity_id).count() == 1

    response = client.post(toggle_url)
    assert response.status_code == 200
    assert b"Total: 0" in response.data
    with session_factory() as session:
        assert session.query(Entry).filter_by(activity_id=activity_id).count() == 0


def test_toggle_unknown_activity_is_404(client, seed_categories):
    response = client.post(f"/entry/{DAY.isoformat()}/activities/9999/toggle")

    assert response.status_code == 404


def test_week_view_has_seven_day_cells(client, seed_categories):
    response = client.get(f"/week/{DAY.isoformat()}")

    assert response.status_code == 200
    assert response.data.count(b'class="day-cell"') == 7
    assert b"Week total: 0" in response.data
    assert b"rollup-bars-horizontal" in response.data
    assert response.data.count(b'class="hbar-row"') == 2  # one per seeded category


def test_month_view_has_one_cell_per_day(client, seed_categories):
    response = client.get(f"/month/{DAY.year}/{DAY.month}")

    assert response.status_code == 200
    days_in_month = calendar.monthrange(DAY.year, DAY.month)[1]
    assert response.data.count(b'class="day-cell"') == days_in_month
    assert b"Month total: 0" in response.data
    assert b"rollup-bars" in response.data


def test_month_view_bad_month_is_404(client, seed_categories):
    response = client.get(f"/month/{DAY.year}/13")

    assert response.status_code == 404


def test_entry_view_lists_status_activities_without_score_suffix(
    client, seed_categories, seed_status_category
):
    response = client.get(f"/entry/{DAY.isoformat()}")

    assert response.status_code == 200
    assert b"Wanted to go back to bed" in response.data
    assert b"Did too much" in response.data
    assert b"Did too much (0)" not in response.data
    assert b"Wanted to go back to bed (0)" not in response.data


def test_day_view_no_status_style_when_nothing_checked(
    client, seed_categories, seed_status_category
):
    response = client.get(f"/day/{DAY.isoformat()}")

    assert response.status_code == 200
    assert b'<div class="day-status-panel">' in response.data


def test_day_view_status_background_single_color(client, seed_categories, seed_status_category):
    bed = seed_status_category.activities[0]
    client.post(f"/entry/{DAY.isoformat()}/activities/{bed.id}/toggle")

    response = client.get(f"/day/{DAY.isoformat()}")

    assert response.status_code == 200
    assert b"background: #80ffd9; color: #1a1a1a;" in response.data


def test_day_view_status_background_gradient_when_both_checked(
    client, seed_categories, seed_status_category
):
    bed, did_too_much = seed_status_category.activities
    client.post(f"/entry/{DAY.isoformat()}/activities/{bed.id}/toggle")
    client.post(f"/entry/{DAY.isoformat()}/activities/{did_too_much.id}/toggle")

    response = client.get(f"/day/{DAY.isoformat()}")

    assert response.status_code == 200
    assert b"linear-gradient(135deg, #80ffd9, #ba6ffc)" in response.data


def test_week_view_day_cell_shows_status_background(
    client, seed_categories, seed_status_category
):
    bed = seed_status_category.activities[0]
    client.post(f"/entry/{DAY.isoformat()}/activities/{bed.id}/toggle")

    response = client.get(f"/week/{DAY.isoformat()}")

    assert response.status_code == 200
    assert b"background: #80ffd9; color: #1a1a1a;" in response.data


def test_status_activities_never_appear_as_rollup_bars(
    client, seed_categories, seed_status_category
):
    bed = seed_status_category.activities[0]
    client.post(f"/entry/{DAY.isoformat()}/activities/{bed.id}/toggle")

    response = client.get(f"/week/{DAY.isoformat()}")

    assert response.status_code == 200
    assert b"Status" not in response.data


def test_insights_view_shows_insight_grid(client, engine, seed_categories, seed_status_category):
    bed, did_too_much = seed_status_category.activities
    _add_insight(engine, "Bed and did too much", bed, [(did_too_much, "before")])
    next_day = DAY + datetime.timedelta(days=1)
    client.post(f"/entry/{DAY.isoformat()}/activities/{did_too_much.id}/toggle")
    client.post(f"/entry/{next_day.isoformat()}/activities/{bed.id}/toggle")

    response = client.get("/insights")

    assert response.status_code == 200
    assert b"Bed and did too much" in response.data
    assert b"Did too much (day before)" in response.data
    assert DAY.strftime("%b %-d, %Y").encode() in response.data


def test_insights_view_insight_grid_marks_unmatched_day(client, engine, seed_categories, seed_status_category):
    bed, did_too_much = seed_status_category.activities
    _add_insight(engine, "Bed and did too much", bed, [(did_too_much, "before")])
    # bed checked with no did_too_much the day before
    client.post(f"/entry/{DAY.isoformat()}/activities/{bed.id}/toggle")

    response = client.get("/insights")

    assert response.status_code == 200
    assert "&mdash;".encode() in response.data


def test_insights_view_insight_grid_shows_previous_day_total(
    client, engine, seed_categories, seed_status_category
):
    morning_routine = seed_categories["home"].activities[0]
    bed, did_too_much = seed_status_category.activities
    _add_insight(engine, "Bed and did too much", bed, [(did_too_much, "before")])
    client.post(f"/entry/{DAY.isoformat()}/activities/{morning_routine.id}/toggle")
    client.post(
        f"/entry/{(DAY + datetime.timedelta(days=1)).isoformat()}/activities/{bed.id}/toggle"
    )

    response = client.get("/insights")

    assert response.status_code == 200
    assert b">1<" in response.data


def test_insights_view_no_data(client, seed_categories, seed_status_category):
    response = client.get("/insights")

    assert response.status_code == 200
    # no insights -> no grids at all, just the streaks card and a prompt to add rules
    assert response.data.count(b'class="insight-card"') == 1
    assert b"Manage what's compared to what" in response.data


def test_insights_view_only_shows_created_insights(
    client, engine, seed_categories, seed_status_category
):
    bed, did_too_much = seed_status_category.activities
    with make_session_factory(engine)() as session:
        session.add(
            Activity(name="Headache", score=0, sort_order=2, category_id=seed_status_category.id)
        )
        session.commit()
    _add_insight(engine, "Bed and did too much", bed, [(did_too_much, "before")])

    response = client.get("/insights")

    assert response.status_code == 200
    assert b"Bed and did too much" in response.data
    assert b"<summary>Headache</summary>" not in response.data


def test_insights_view_invalid_granularity_is_404(client, seed_categories, seed_status_category):
    response = client.get("/insights?granularity=year")

    assert response.status_code == 404


def test_insights_view_week_granularity(client, engine, seed_categories, seed_status_category):
    bed, did_too_much = seed_status_category.activities
    _add_insight(engine, "Bed and did too much", bed, [(did_too_much, "before")])
    client.post(f"/entry/{DAY.isoformat()}/activities/{bed.id}/toggle")

    response = client.get("/insights?granularity=week")

    assert response.status_code == 200


def test_insights_view_month_granularity(client, engine, seed_categories, seed_status_category):
    bed, did_too_much = seed_status_category.activities
    _add_insight(engine, "Bed and did too much", bed, [(did_too_much, "before")])
    client.post(f"/entry/{DAY.isoformat()}/activities/{bed.id}/toggle")

    response = client.get("/insights?granularity=month")

    assert response.status_code == 200


def test_insights_view_grid_cards_are_collapsed_by_default(
    client, engine, seed_categories, seed_status_category
):
    bed, did_too_much = seed_status_category.activities
    _add_insight(engine, "Bed and did too much", bed, [(did_too_much, "before")])

    response = client.get("/insights")

    assert response.status_code == 200
    assert b"<details" in response.data
    assert b"<details open" not in response.data


def test_insights_view_shows_streaks(client, seed_categories, seed_status_category):
    bed, did_too_much = seed_status_category.activities
    client.post(f"/entry/{DAY.isoformat()}/activities/{did_too_much.id}/toggle")

    response = client.get("/insights")

    assert response.status_code == 200
    assert b"Streaks" in response.data
    assert b"Did too much" in response.data


def test_insights_view_streaks_include_never_checked_activities(
    client, seed_categories, seed_status_category
):
    response = client.get("/insights")

    assert response.status_code == 200
    assert b"never checked" in response.data


def test_activities_view_lists_scored_activities_only(
    client, seed_categories, seed_status_category
):
    response = client.get("/activities")

    assert response.status_code == 200
    assert b"Morning Routine" in response.data
    assert b"Walked the Dog" in response.data
    assert b"Status" not in response.data
    assert b"Wanted to go back to bed" not in response.data


def test_update_activity_score_changes_score(client, seed_categories):
    morning_routine = seed_categories["home"].activities[0]

    response = client.post(f"/activities/{morning_routine.id}/score", data={"score": "5"})

    assert response.status_code == 200
    assert b'value="5"' in response.data


def test_update_activity_score_applies_retroactively(client, seed_categories):
    morning_routine = seed_categories["home"].activities[0]
    client.post(f"/entry/{DAY.isoformat()}/activities/{morning_routine.id}/toggle")

    client.post(f"/activities/{morning_routine.id}/score", data={"score": "7"})

    response = client.get(f"/day/{DAY.isoformat()}")
    assert b"Total: 7" in response.data


def test_update_activity_score_rejects_negative(client, seed_categories):
    morning_routine = seed_categories["home"].activities[0]

    response = client.post(f"/activities/{morning_routine.id}/score", data={"score": "-1"})

    assert response.status_code == 400


def test_update_activity_score_rejects_non_numeric(client, seed_categories):
    morning_routine = seed_categories["home"].activities[0]

    response = client.post(f"/activities/{morning_routine.id}/score", data={"score": "abc"})

    assert response.status_code == 400


def test_update_activity_score_unknown_activity_is_404(client, seed_categories):
    response = client.post("/activities/999/score", data={"score": "1"})

    assert response.status_code == 404


def test_insight_rules_view_lists_categories_for_the_form(
    client, seed_categories, seed_status_category
):
    response = client.get("/insights/rules")

    assert response.status_code == 200
    assert b"No insights defined yet" in response.data
    assert b"Walked the Dog" in response.data  # any scored activity is selectable
    assert b"Did too much" in response.data  # so is any status activity


def test_create_insight_requires_unique_name(client, engine, seed_categories):
    morning_routine = seed_categories["home"].activities[0]
    data = {"name": "My Insight", "focus_activity_id": morning_routine.id}

    response = client.post("/insights/rules", data=data)
    assert response.status_code == 200
    with make_session_factory(engine)() as session:
        assert session.query(Insight).count() == 1

    response = client.post("/insights/rules", data=data)
    assert response.status_code == 400
    with make_session_factory(engine)() as session:
        assert session.query(Insight).count() == 1


def test_create_insight_rejects_blank_name(client, seed_categories):
    morning_routine = seed_categories["home"].activities[0]

    response = client.post(
        "/insights/rules", data={"name": "  ", "focus_activity_id": morning_routine.id}
    )

    assert response.status_code == 400


def test_create_insight_leg_allows_any_activity_pair(client, engine, seed_categories):
    walked_the_dog = seed_categories["exercise"].activities[0]
    morning_routine = seed_categories["home"].activities[0]
    insight_id = _add_insight(engine, "My Insight", morning_routine)

    response = client.post(
        f"/insights/rules/{insight_id}/legs",
        data={"predictor_activity_id": walked_the_dog.id, "direction": "after"},
    )

    assert response.status_code == 200
    assert b"My Insight" in response.data
    assert b"Walked the Dog" in response.data
    assert b"Day after" in response.data
    with make_session_factory(engine)() as session:
        assert session.query(InsightRule).count() == 1


def test_create_insight_leg_duplicate_is_a_noop(client, engine, seed_categories):
    walked_the_dog = seed_categories["exercise"].activities[0]
    morning_routine = seed_categories["home"].activities[0]
    insight_id = _add_insight(engine, "My Insight", morning_routine)
    data = {"predictor_activity_id": walked_the_dog.id, "direction": "before"}

    client.post(f"/insights/rules/{insight_id}/legs", data=data)
    response = client.post(f"/insights/rules/{insight_id}/legs", data=data)

    assert response.status_code == 200
    with make_session_factory(engine)() as session:
        assert session.query(InsightRule).count() == 1


def test_create_insight_leg_rejects_predictor_equal_focus(client, engine, seed_categories):
    morning_routine = seed_categories["home"].activities[0]
    insight_id = _add_insight(engine, "My Insight", morning_routine)

    response = client.post(
        f"/insights/rules/{insight_id}/legs",
        data={"predictor_activity_id": morning_routine.id, "direction": "before"},
    )

    assert response.status_code == 400


def test_create_insight_leg_rejects_invalid_direction(client, engine, seed_categories):
    walked_the_dog = seed_categories["exercise"].activities[0]
    morning_routine = seed_categories["home"].activities[0]
    insight_id = _add_insight(engine, "My Insight", morning_routine)

    response = client.post(
        f"/insights/rules/{insight_id}/legs",
        data={"predictor_activity_id": walked_the_dog.id, "direction": "sideways"},
    )

    assert response.status_code == 400


def test_create_insight_leg_unknown_insight_is_404(client, seed_categories):
    walked_the_dog = seed_categories["exercise"].activities[0]

    response = client.post(
        "/insights/rules/999/legs",
        data={"predictor_activity_id": walked_the_dog.id, "direction": "before"},
    )

    assert response.status_code == 404


def test_delete_insight_leg_removes_it_and_it_stops_appearing_on_insights(
    client, engine, seed_categories, seed_status_category
):
    bed, did_too_much = seed_status_category.activities
    insight_id = _add_insight(engine, "Bed and did too much", bed, [(did_too_much, "before")])
    with make_session_factory(engine)() as session:
        [rule] = session.query(InsightRule).all()
        rule_id = rule.id

    response = client.post(f"/insights/rules/{insight_id}/legs/{rule_id}/delete")

    assert response.status_code == 200
    with make_session_factory(engine)() as session:
        assert session.query(InsightRule).count() == 0

    insights_response = client.get("/insights")
    # the insight itself still shows (it's user-created), just with no legs/columns
    assert b"Bed and did too much" in insights_response.data
    assert b"Did too much (day before)" not in insights_response.data


def test_delete_insight_leg_unknown_id_is_404(client, engine, seed_categories):
    morning_routine = seed_categories["home"].activities[0]
    insight_id = _add_insight(engine, "My Insight", morning_routine)

    response = client.post(f"/insights/rules/{insight_id}/legs/999/delete")

    assert response.status_code == 404


def test_delete_insight_removes_it_and_its_legs(
    client, engine, seed_categories, seed_status_category
):
    bed, did_too_much = seed_status_category.activities
    insight_id = _add_insight(engine, "Bed and did too much", bed, [(did_too_much, "before")])

    response = client.post(f"/insights/rules/{insight_id}/delete")

    assert response.status_code == 200
    with make_session_factory(engine)() as session:
        assert session.query(Insight).count() == 0
        assert session.query(InsightRule).count() == 0

    insights_response = client.get("/insights")
    assert b"Bed and did too much" not in insights_response.data


def test_delete_insight_unknown_id_is_404(client, seed_categories):
    response = client.post("/insights/rules/999/delete")

    assert response.status_code == 404
