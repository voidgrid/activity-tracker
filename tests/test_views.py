import calendar
import datetime

from activity_tracker.db import make_session_factory
from activity_tracker.models import Activity, Category, Entry, Insight, InsightRule

DAY = datetime.date(2026, 7, 17)  # a Friday


def _add_insight(engine, name, focus, legs=()):
    """legs: iterable of (predictor_activity, direction) or
    (predictor_activity, direction, negate) tuples. Returns the new insight's id."""
    with make_session_factory(engine)() as session:
        next_sort_order = session.query(Insight).count()
        insight = Insight(name=name, focus_activity_id=focus.id, sort_order=next_sort_order)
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


def test_day_and_week_views_never_tint_backgrounds_even_when_status_activities_checked(
    client, seed_categories, seed_status_category
):
    """Day/week/month background tinting by status_color was removed —
    Insights supersedes it. Checking status activities must never emit a
    background style anywhere."""
    bed, did_too_much = seed_status_category.activities
    client.post(f"/entry/{DAY.isoformat()}/activities/{bed.id}/toggle")
    client.post(f"/entry/{DAY.isoformat()}/activities/{did_too_much.id}/toggle")

    day_response = client.get(f"/day/{DAY.isoformat()}")
    week_response = client.get(f"/week/{DAY.isoformat()}")

    assert day_response.status_code == 200
    assert week_response.status_code == 200
    assert b"background: #" not in day_response.data
    assert b"linear-gradient" not in day_response.data
    assert b"background: #" not in week_response.data
    assert b"linear-gradient" not in week_response.data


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


def test_insights_view_renders_score_leg_cell(client, engine, seed_categories, seed_status_category):
    bed = seed_status_category.activities[0]
    dog = seed_categories["exercise"].activities[0]  # score 2
    with make_session_factory(engine)() as session:
        insight = Insight(name="Bed vs prior activity", focus_activity_id=bed.id)
        insight.rules.append(
            InsightRule(target_activity_id=bed.id, predictor_score=True, direction="before")
        )
        session.add(insight)
        session.commit()
    client.post(f"/entry/{DAY.isoformat()}/activities/{bed.id}/toggle")
    prev_day = DAY - datetime.timedelta(days=1)
    client.post(f"/entry/{prev_day.isoformat()}/activities/{dog.id}/toggle")

    response = client.get("/insights")

    assert response.status_code == 200
    assert b"Total activity score (day before)" in response.data
    # the score (2) rendered as a link to the offset day
    assert f'/day/{prev_day.isoformat()}'.encode() in response.data


def test_insights_view_insight_grid_marks_unmatched_day(client, engine, seed_categories, seed_status_category):
    bed, did_too_much = seed_status_category.activities
    _add_insight(engine, "Bed and did too much", bed, [(did_too_much, "before")])
    # bed checked with no did_too_much the day before
    client.post(f"/entry/{DAY.isoformat()}/activities/{bed.id}/toggle")

    response = client.get("/insights")

    assert response.status_code == 200
    assert "&mdash;".encode() in response.data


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


def test_activities_view_lists_scored_and_status_activities(
    client, seed_categories, seed_status_category
):
    response = client.get("/activities")

    assert response.status_code == 200
    assert b"Morning Routine" in response.data
    assert b"Walked the Dog" in response.data
    assert b"Status" in response.data
    assert b"Wanted to go back to bed" in response.data


def test_activities_view_hides_score_input_for_status_activities(
    client, seed_categories, seed_status_category
):
    bed = seed_status_category.activities[0]

    response = client.get("/activities")

    assert response.status_code == 200
    assert f'hx-post="/activities/{bed.id}/score"'.encode() not in response.data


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
    data = {"name": "My Insight", "focus_target": f"activity:{morning_routine.id}"}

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
        "/insights/rules", data={"name": "  ", "focus_target": f"activity:{morning_routine.id}"}
    )

    assert response.status_code == 400


def test_create_insight_leg_allows_any_activity_pair(client, engine, seed_categories):
    walked_the_dog = seed_categories["exercise"].activities[0]
    morning_routine = seed_categories["home"].activities[0]
    insight_id = _add_insight(engine, "My Insight", morning_routine)

    response = client.post(
        f"/insights/rules/{insight_id}/legs",
        data={"predictor_target": f"activity:{walked_the_dog.id}", "direction": "after"},
    )

    assert response.status_code == 200
    assert b"My Insight" in response.data
    assert b"Walked the Dog" in response.data
    assert b"Day after" in response.data
    with make_session_factory(engine)() as session:
        assert session.query(InsightRule).count() == 1


def test_create_insight_leg_allows_same_day_direction(client, engine, seed_categories):
    walked_the_dog = seed_categories["exercise"].activities[0]
    morning_routine = seed_categories["home"].activities[0]
    insight_id = _add_insight(engine, "My Insight", morning_routine)

    response = client.post(
        f"/insights/rules/{insight_id}/legs",
        data={"predictor_target": f"activity:{walked_the_dog.id}", "direction": "same"},
    )

    assert response.status_code == 200
    assert b"Same day" in response.data
    with make_session_factory(engine)() as session:
        [rule] = session.query(InsightRule).all()
        assert rule.direction == "same"


def test_create_insight_leg_duplicate_is_a_noop(client, engine, seed_categories):
    walked_the_dog = seed_categories["exercise"].activities[0]
    morning_routine = seed_categories["home"].activities[0]
    insight_id = _add_insight(engine, "My Insight", morning_routine)
    data = {"predictor_target": f"activity:{walked_the_dog.id}", "direction": "before"}

    client.post(f"/insights/rules/{insight_id}/legs", data=data)
    response = client.post(f"/insights/rules/{insight_id}/legs", data=data)

    assert response.status_code == 200
    with make_session_factory(engine)() as session:
        assert session.query(InsightRule).count() == 1


def test_create_insight_leg_ignores_negate_field(client, engine, seed_categories):
    walked_the_dog = seed_categories["exercise"].activities[0]
    morning_routine = seed_categories["home"].activities[0]
    insight_id = _add_insight(engine, "My Insight", morning_routine)

    response = client.post(
        f"/insights/rules/{insight_id}/legs",
        data={"predictor_target": f"activity:{walked_the_dog.id}", "direction": "before", "negate": "on"},
    )

    assert response.status_code == 200
    with make_session_factory(engine)() as session:
        [rule] = session.query(InsightRule).all()
        assert rule.negate is False


def test_create_insight_leg_rejects_predictor_equal_focus(client, engine, seed_categories):
    morning_routine = seed_categories["home"].activities[0]
    insight_id = _add_insight(engine, "My Insight", morning_routine)

    response = client.post(
        f"/insights/rules/{insight_id}/legs",
        data={"predictor_target": f"activity:{morning_routine.id}", "direction": "before"},
    )

    assert response.status_code == 400


def test_create_insight_leg_rejects_invalid_direction(client, engine, seed_categories):
    walked_the_dog = seed_categories["exercise"].activities[0]
    morning_routine = seed_categories["home"].activities[0]
    insight_id = _add_insight(engine, "My Insight", morning_routine)

    response = client.post(
        f"/insights/rules/{insight_id}/legs",
        data={"predictor_target": f"activity:{walked_the_dog.id}", "direction": "sideways"},
    )

    assert response.status_code == 400


def test_create_insight_leg_unknown_insight_is_404(client, seed_categories):
    walked_the_dog = seed_categories["exercise"].activities[0]

    response = client.post(
        "/insights/rules/999/legs",
        data={"predictor_target": f"activity:{walked_the_dog.id}", "direction": "before"},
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


def test_rename_insight_changes_name(client, engine, seed_categories):
    morning_routine = seed_categories["home"].activities[0]
    insight_id = _add_insight(engine, "Old name", morning_routine)

    response = client.post(f"/insights/rules/{insight_id}/rename", data={"name": "New name"})

    assert response.status_code == 200
    assert b"New name" in response.data
    assert b"Old name" not in response.data


def test_rename_insight_rejects_duplicate_name(client, engine, seed_categories):
    morning_routine = seed_categories["home"].activities[0]
    _add_insight(engine, "Taken", morning_routine)
    insight_id = _add_insight(engine, "Other", morning_routine)

    response = client.post(f"/insights/rules/{insight_id}/rename", data={"name": "Taken"})

    assert response.status_code == 400


def test_rename_insight_rejects_blank_name(client, engine, seed_categories):
    morning_routine = seed_categories["home"].activities[0]
    insight_id = _add_insight(engine, "Name", morning_routine)

    response = client.post(f"/insights/rules/{insight_id}/rename", data={"name": "  "})

    assert response.status_code == 400


def test_change_insight_focus_updates_focus_and_legacy_target(client, engine, seed_categories):
    morning_routine = seed_categories["home"].activities[0]
    walked_the_dog = seed_categories["exercise"].activities[0]
    insight_id = _add_insight(engine, "My Insight", morning_routine, [(walked_the_dog, "before")])

    with make_session_factory(engine)() as session:
        new_focus = Activity(name="New Focus", score=1, sort_order=99, category_id=seed_categories["home"].id)
        session.add(new_focus)
        session.commit()
        new_focus_id = new_focus.id

    response = client.post(
        f"/insights/rules/{insight_id}/focus", data={"focus_target": f"activity:{new_focus_id}"}
    )

    assert response.status_code == 200
    with make_session_factory(engine)() as session:
        insight = session.get(Insight, insight_id)
        assert insight.focus_activity_id == new_focus_id
        assert all(rule.target_activity_id == new_focus_id for rule in insight.rules)


def test_change_insight_focus_rejects_conflict_with_existing_predictor(client, engine, seed_categories):
    morning_routine = seed_categories["home"].activities[0]
    walked_the_dog = seed_categories["exercise"].activities[0]
    insight_id = _add_insight(engine, "My Insight", morning_routine, [(walked_the_dog, "before")])

    response = client.post(
        f"/insights/rules/{insight_id}/focus", data={"focus_target": f"activity:{walked_the_dog.id}"}
    )

    assert response.status_code == 400


def test_create_insight_with_category_focus_and_negate(client, engine, seed_categories):
    exercise_id = seed_categories["exercise"].id

    response = client.post(
        "/insights/rules",
        data={
            "name": "Didn't exercise",
            "focus_target": f"category:{exercise_id}",
            "focus_negate": "on",
        },
    )

    assert response.status_code == 200
    with make_session_factory(engine)() as session:
        insight = session.query(Insight).filter_by(name="Didn't exercise").one()
        assert insight.focus_activity_id is None
        assert insight.focus_category_id == exercise_id
        assert insight.focus_negate is True


def test_toggle_insight_focus_negate_flips_in_place(client, engine, seed_categories):
    morning_routine = seed_categories["home"].activities[0]
    insight_id = _add_insight(engine, "My Insight", morning_routine)

    response = client.post(f"/insights/rules/{insight_id}/focus-negate")

    assert response.status_code == 200
    with make_session_factory(engine)() as session:
        assert session.get(Insight, insight_id).focus_negate is True

    response = client.post(f"/insights/rules/{insight_id}/focus-negate")

    assert response.status_code == 200
    with make_session_factory(engine)() as session:
        assert session.get(Insight, insight_id).focus_negate is False


def test_toggle_insight_focus_negate_unknown_id_is_404(client, seed_categories):
    response = client.post("/insights/rules/999/focus-negate")

    assert response.status_code == 404


def test_create_insight_leg_with_category_predictor(client, engine, seed_categories):
    morning_routine = seed_categories["home"].activities[0]
    exercise_id = seed_categories["exercise"].id
    insight_id = _add_insight(engine, "My Insight", morning_routine)

    response = client.post(
        f"/insights/rules/{insight_id}/legs",
        data={"predictor_target": f"category:{exercise_id}", "direction": "before"},
    )

    assert response.status_code == 200
    assert b"Exercise" in response.data
    with make_session_factory(engine)() as session:
        [rule] = session.query(InsightRule).all()
        assert rule.predictor_activity_id is None
        assert rule.predictor_category_id == exercise_id


def test_create_insight_leg_rejects_category_predictor_equal_category_focus(
    client, engine, seed_categories
):
    exercise_id = seed_categories["exercise"].id
    with make_session_factory(engine)() as session:
        insight = Insight(name="My Insight", focus_category_id=exercise_id)
        session.add(insight)
        session.commit()
        insight_id = insight.id

    response = client.post(
        f"/insights/rules/{insight_id}/legs",
        data={"predictor_target": f"category:{exercise_id}", "direction": "before"},
    )

    assert response.status_code == 400


def test_create_insight_leg_with_total_score_predictor(client, engine, seed_categories):
    morning_routine = seed_categories["home"].activities[0]
    insight_id = _add_insight(engine, "My Insight", morning_routine)

    response = client.post(
        f"/insights/rules/{insight_id}/legs",
        data={"predictor_target": "score:total", "direction": "before"},
    )

    assert response.status_code == 200
    assert b"Total activity score" in response.data
    with make_session_factory(engine)() as session:
        [rule] = session.query(InsightRule).all()
        assert rule.predictor_score is True
        assert rule.predictor_activity_id is None
        assert rule.predictor_category_id is None


def test_create_insight_leg_with_category_score_predictor(client, engine, seed_categories):
    morning_routine = seed_categories["home"].activities[0]
    exercise_id = seed_categories["exercise"].id
    insight_id = _add_insight(engine, "My Insight", morning_routine)

    response = client.post(
        f"/insights/rules/{insight_id}/legs",
        data={"predictor_target": f"score:{exercise_id}", "direction": "same"},
    )

    assert response.status_code == 200
    assert b"Exercise score" in response.data
    with make_session_factory(engine)() as session:
        [rule] = session.query(InsightRule).all()
        assert rule.predictor_score is True
        assert rule.predictor_category_id == exercise_id


def test_score_and_checked_predictor_for_same_category_coexist(
    client, engine, seed_categories
):
    morning_routine = seed_categories["home"].activities[0]
    exercise_id = seed_categories["exercise"].id
    insight_id = _add_insight(engine, "My Insight", morning_routine)

    client.post(
        f"/insights/rules/{insight_id}/legs",
        data={"predictor_target": f"category:{exercise_id}", "direction": "before"},
    )
    client.post(
        f"/insights/rules/{insight_id}/legs",
        data={"predictor_target": f"score:{exercise_id}", "direction": "before"},
    )

    with make_session_factory(engine)() as session:
        assert session.query(InsightRule).count() == 2


def test_create_insight_leg_rejects_score_of_status_category(
    client, engine, seed_categories, seed_status_category
):
    morning_routine = seed_categories["home"].activities[0]
    insight_id = _add_insight(engine, "My Insight", morning_routine)

    response = client.post(
        f"/insights/rules/{insight_id}/legs",
        data={"predictor_target": f"score:{seed_status_category.id}", "direction": "before"},
    )

    assert response.status_code == 400


def test_create_insight_rejects_score_as_focus(client, engine, seed_categories):
    response = client.post(
        "/insights/rules",
        data={"name": "Bad", "focus_target": "score:total"},
    )

    assert response.status_code == 400


def test_change_insight_focus_rejects_score(client, engine, seed_categories):
    morning_routine = seed_categories["home"].activities[0]
    insight_id = _add_insight(engine, "My Insight", morning_routine)

    response = client.post(
        f"/insights/rules/{insight_id}/focus", data={"focus_target": "score:total"}
    )

    assert response.status_code == 400


def test_change_insight_focus_to_category(client, engine, seed_categories):
    morning_routine = seed_categories["home"].activities[0]
    exercise_id = seed_categories["exercise"].id
    insight_id = _add_insight(engine, "My Insight", morning_routine)

    response = client.post(
        f"/insights/rules/{insight_id}/focus", data={"focus_target": f"category:{exercise_id}"}
    )

    assert response.status_code == 200
    with make_session_factory(engine)() as session:
        insight = session.get(Insight, insight_id)
        assert insight.focus_activity_id is None
        assert insight.focus_category_id == exercise_id


def test_move_insight_swaps_sort_order(client, engine, seed_categories):
    morning_routine = seed_categories["home"].activities[0]
    first_id = _add_insight(engine, "First", morning_routine)
    second_id = _add_insight(engine, "Second", morning_routine)

    response = client.post(f"/insights/rules/{second_id}/move", data={"direction": "up"})

    assert response.status_code == 200
    with make_session_factory(engine)() as session:
        first = session.get(Insight, first_id)
        second = session.get(Insight, second_id)
        assert second.sort_order < first.sort_order


def test_move_insight_at_edge_is_a_noop(client, engine, seed_categories):
    morning_routine = seed_categories["home"].activities[0]
    insight_id = _add_insight(engine, "Only one", morning_routine)

    response = client.post(f"/insights/rules/{insight_id}/move", data={"direction": "up"})

    assert response.status_code == 200


def test_update_insight_rule_direction_changes_in_place(client, engine, seed_categories):
    morning_routine = seed_categories["home"].activities[0]
    walked_the_dog = seed_categories["exercise"].activities[0]
    insight_id = _add_insight(engine, "My Insight", morning_routine, [(walked_the_dog, "before")])
    with make_session_factory(engine)() as session:
        [rule] = session.query(InsightRule).all()
        rule_id = rule.id

    response = client.post(
        f"/insights/rules/{insight_id}/legs/{rule_id}/direction", data={"direction": "after"}
    )

    assert response.status_code == 200
    with make_session_factory(engine)() as session:
        assert session.get(InsightRule, rule_id).direction == "after"


def test_update_insight_rule_direction_rejects_conflict(client, engine, seed_categories):
    morning_routine = seed_categories["home"].activities[0]
    walked_the_dog = seed_categories["exercise"].activities[0]
    insight_id = _add_insight(
        engine, "My Insight", morning_routine, [(walked_the_dog, "before"), (walked_the_dog, "after")]
    )
    with make_session_factory(engine)() as session:
        rules = session.query(InsightRule).filter(InsightRule.insight_id == insight_id).all()
        before_rule_id = next(r.id for r in rules if r.direction == "before")

    response = client.post(
        f"/insights/rules/{insight_id}/legs/{before_rule_id}/direction", data={"direction": "after"}
    )

    assert response.status_code == 400


def test_move_insight_rule_swaps_sort_order_within_insight(client, engine, seed_categories):
    morning_routine = seed_categories["home"].activities[0]
    walked_the_dog = seed_categories["exercise"].activities[0]
    with make_session_factory(engine)() as session:
        other = Activity(name="Other predictor", score=1, sort_order=5, category_id=seed_categories["exercise"].id)
        session.add(other)
        session.commit()
        other_id = other.id

    insight_id = _add_insight(
        engine, "My Insight", morning_routine, [(walked_the_dog, "before")]
    )
    with make_session_factory(engine)() as session:
        insight = session.get(Insight, insight_id)
        insight.rules.append(
            InsightRule(target_activity_id=morning_routine.id, predictor_activity_id=other_id, direction="before", sort_order=1)
        )
        session.commit()
        first_rule_id, second_rule_id = (r.id for r in insight.rules)

    response = client.post(
        f"/insights/rules/{insight_id}/legs/{second_rule_id}/move", data={"direction": "up"}
    )

    assert response.status_code == 200
    with make_session_factory(engine)() as session:
        first_rule = session.get(InsightRule, first_rule_id)
        second_rule = session.get(InsightRule, second_rule_id)
        assert second_rule.sort_order < first_rule.sort_order


def test_rename_activity_changes_name(client, seed_categories):
    morning_routine = seed_categories["home"].activities[0]

    response = client.post(f"/activities/{morning_routine.id}/rename", data={"name": "Renamed"})

    assert response.status_code == 200
    assert b"Renamed" in response.data


def test_rename_activity_rejects_blank(client, seed_categories):
    morning_routine = seed_categories["home"].activities[0]

    response = client.post(f"/activities/{morning_routine.id}/rename", data={"name": " "})

    assert response.status_code == 400


def test_move_activity_category_changes_category(client, engine, seed_categories):
    morning_routine = seed_categories["home"].activities[0]
    exercise_id = seed_categories["exercise"].id

    response = client.post(
        f"/activities/{morning_routine.id}/category", data={"category_id": exercise_id}
    )

    assert response.status_code == 200
    with make_session_factory(engine)() as session:
        assert session.get(Activity, morning_routine.id).category_id == exercise_id


def test_move_activity_category_unknown_category_is_400(client, seed_categories):
    morning_routine = seed_categories["home"].activities[0]

    response = client.post(f"/activities/{morning_routine.id}/category", data={"category_id": 999})

    assert response.status_code == 400


def test_toggle_activity_active_retires_and_reactivates(client, engine, seed_categories):
    morning_routine = seed_categories["home"].activities[0]

    response = client.post(f"/activities/{morning_routine.id}/toggle-active")
    assert response.status_code == 200
    with make_session_factory(engine)() as session:
        assert session.get(Activity, morning_routine.id).is_active is False

    response = client.post(f"/activities/{morning_routine.id}/toggle-active")
    assert response.status_code == 200
    with make_session_factory(engine)() as session:
        assert session.get(Activity, morning_routine.id).is_active is True


def test_create_activity_in_scored_category(client, engine, seed_categories):
    home_id = seed_categories["home"].id

    response = client.post(
        "/activities", data={"name": "New Activity", "category_id": home_id, "score": "3"}
    )

    assert response.status_code == 200
    assert b"New Activity" in response.data
    with make_session_factory(engine)() as session:
        activity = session.query(Activity).filter_by(name="New Activity").one()
        assert activity.score == 3
        assert activity.category_id == home_id


def test_create_activity_in_status_category_defaults_score_to_zero(
    client, engine, seed_categories, seed_status_category
):
    response = client.post(
        "/activities",
        data={"name": "New Status Activity", "category_id": seed_status_category.id, "score": "5"},
    )

    assert response.status_code == 200
    with make_session_factory(engine)() as session:
        activity = session.query(Activity).filter_by(name="New Status Activity").one()
        assert activity.score == 0


def test_create_activity_rejects_blank_name(client, seed_categories):
    home_id = seed_categories["home"].id

    response = client.post("/activities", data={"name": " ", "category_id": home_id})

    assert response.status_code == 400


def test_create_activity_rejects_unknown_category(client, seed_categories):
    response = client.post("/activities", data={"name": "X", "category_id": 999})

    assert response.status_code == 400


def test_create_category_adds_new_category(client, engine, seed_categories):
    response = client.post("/categories", data={"name": "New Category"})

    assert response.status_code == 200
    assert b"New Category" in response.data
    with make_session_factory(engine)() as session:
        category = session.query(Category).filter_by(name="New Category").one()
        assert category.is_status is False


def test_create_category_with_is_status_checkbox(client, engine, seed_categories):
    response = client.post("/categories", data={"name": "New Status Category", "is_status": "on"})

    assert response.status_code == 200
    with make_session_factory(engine)() as session:
        category = session.query(Category).filter_by(name="New Status Category").one()
        assert category.is_status is True


def test_create_category_rejects_duplicate_name(client, seed_categories):
    response = client.post("/categories", data={"name": "Home"})

    assert response.status_code == 400


def test_rename_category_changes_name(client, seed_categories):
    home_id = seed_categories["home"].id

    response = client.post(f"/categories/{home_id}/rename", data={"name": "Household"})

    assert response.status_code == 200
    assert b"Household" in response.data


def test_rename_category_rejects_duplicate(client, seed_categories):
    home_id = seed_categories["home"].id

    response = client.post(f"/categories/{home_id}/rename", data={"name": "Exercise"})

    assert response.status_code == 400


def test_move_category_swaps_sort_order(client, engine, seed_categories):
    home_id = seed_categories["home"].id
    exercise_id = seed_categories["exercise"].id

    response = client.post(f"/categories/{exercise_id}/move", data={"direction": "up"})

    assert response.status_code == 200
    with make_session_factory(engine)() as session:
        home = session.get(Category, home_id)
        exercise = session.get(Category, exercise_id)
        assert exercise.sort_order < home.sort_order


def _create_window_insight(client, name="Bed window", window_days=3):
    response = client.post(
        "/insights/rules", data={"name": name, "window_days": window_days}
    )
    assert response.status_code == 200
    return response


def test_create_window_insight_shows_symptom_and_split_pickers(
    client, engine, seed_categories, seed_status_category
):
    _create_window_insight(client)

    response = client.get("/insights/rules")

    assert b"Window (days)" in response.data
    assert b"Symptoms" in response.data
    assert b"Wanted to go back to bed" in response.data  # a status activity checkbox
    assert b"Activity split" in response.data
    with make_session_factory(engine)() as session:
        insight = session.query(Insight).one()
        assert insight.window_days == 3
        assert insight.focus_activity_id is None


def test_toggle_window_symptom_and_category(
    client, engine, seed_categories, seed_status_category
):
    _create_window_insight(client)
    with make_session_factory(engine)() as session:
        insight_id = session.query(Insight).one().id
    bed = seed_status_category.activities[0]
    exercise_id = seed_categories["exercise"].id

    client.post(f"/insights/rules/{insight_id}/symptoms/{bed.id}")
    client.post(f"/insights/rules/{insight_id}/window-categories/{exercise_id}")

    with make_session_factory(engine)() as session:
        insight = session.get(Insight, insight_id)
        assert [a.id for a in insight.symptom_activities] == [bed.id]
        assert [c.id for c in insight.window_categories] == [exercise_id]

    # toggling again removes them
    client.post(f"/insights/rules/{insight_id}/symptoms/{bed.id}")
    with make_session_factory(engine)() as session:
        assert session.get(Insight, insight_id).symptom_activities == []


def test_insights_page_renders_window_grid_with_totals(
    client, engine, seed_categories, seed_status_category
):
    morning_routine = seed_categories["home"].activities[0]  # score 1
    walked_the_dog = seed_categories["exercise"].activities[0]  # score 2
    bed = seed_status_category.activities[0]
    _create_window_insight(client, window_days=3)
    with make_session_factory(engine)() as session:
        insight = session.query(Insight).one()
        insight.symptom_activities.append(session.get(Activity, bed.id))
        session.add_all(
            [
                Entry(activity_id=bed.id, entry_date=DAY),
                Entry(activity_id=morning_routine.id, entry_date=DAY - datetime.timedelta(days=2)),
                Entry(activity_id=walked_the_dog.id, entry_date=DAY - datetime.timedelta(days=1)),
                Entry(activity_id=walked_the_dog.id, entry_date=DAY),  # symptom day, excluded
            ]
        )
        session.commit()

    response = client.get("/insights")

    assert response.status_code == 200
    assert b"3-day total" in response.data
    assert b"All activity" in response.data


def test_set_window_days_to_zero_converts_back_to_leg_based(
    client, engine, seed_categories, seed_status_category
):
    _create_window_insight(client)
    with make_session_factory(engine)() as session:
        insight_id = session.query(Insight).one().id

    client.post(f"/insights/rules/{insight_id}/window", data={"window_days": "0"})

    with make_session_factory(engine)() as session:
        insight = session.get(Insight, insight_id)
        assert insight.window_days is None
        assert insight.is_window is False
