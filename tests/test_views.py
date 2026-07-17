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


def test_day_view_renders_calendar_bars(client, seed_categories):
    response = client.get(f"/day/{DAY.isoformat()}")

    assert response.status_code == 200
    assert b"Home" in response.data
    assert b"Exercise" in response.data
    assert b"Total: 0" in response.data
    # entry_view has the checkboxes; day_view should not.
    assert b"checkbox" not in response.data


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
    assert b"rollup-bars" in response.data
    assert response.data.count(b"bar-column") == 2  # one per seeded category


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
