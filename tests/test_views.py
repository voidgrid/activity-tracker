import calendar
import datetime

from activity_tracker.db import make_session_factory
from activity_tracker.models import Entry

DAY = datetime.date(2026, 7, 17)  # a Friday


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


def test_insights_view_shows_symptom_grid(client, seed_categories, seed_status_category):
    bed, did_too_much = seed_status_category.activities
    next_day = DAY + datetime.timedelta(days=1)
    client.post(f"/entry/{DAY.isoformat()}/activities/{did_too_much.id}/toggle")
    client.post(f"/entry/{next_day.isoformat()}/activities/{bed.id}/toggle")

    response = client.get("/insights")

    assert response.status_code == 200
    assert b"Wanted to go back to bed" in response.data
    assert b"Did too much" in response.data
    assert DAY.strftime("%b %-d, %Y").encode() in response.data


def test_insights_view_symptom_grid_marks_unmatched_day(client, seed_categories, seed_status_category):
    bed, did_too_much = seed_status_category.activities
    # bed checked with no did_too_much the day before
    client.post(f"/entry/{DAY.isoformat()}/activities/{bed.id}/toggle")

    response = client.get("/insights")

    assert response.status_code == 200
    assert "&mdash;".encode() in response.data


def test_insights_view_symptom_grid_shows_previous_day_total(
    client, seed_categories, seed_status_category
):
    morning_routine = seed_categories["home"].activities[0]
    bed, did_too_much = seed_status_category.activities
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
    assert b'days recorded yet' in response.data


def test_insights_view_shows_every_symptom_even_unchecked(
    client, seed_categories, seed_status_category
):
    response = client.get("/insights")

    assert response.status_code == 200
    assert b"Wanted to go back to bed" in response.data
    assert b"Headache" in response.data
    assert b"Woke up in pain" in response.data


def test_insights_view_invalid_granularity_is_404(client, seed_categories, seed_status_category):
    response = client.get("/insights?granularity=year")

    assert response.status_code == 404


def test_insights_view_week_granularity(client, seed_categories, seed_status_category):
    bed, did_too_much = seed_status_category.activities
    client.post(f"/entry/{DAY.isoformat()}/activities/{bed.id}/toggle")

    response = client.get("/insights?granularity=week")

    assert response.status_code == 200


def test_insights_view_month_granularity(client, seed_categories, seed_status_category):
    bed, did_too_much = seed_status_category.activities
    client.post(f"/entry/{DAY.isoformat()}/activities/{bed.id}/toggle")

    response = client.get("/insights?granularity=month")

    assert response.status_code == 200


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
