import datetime

from activity_tracker.models import Entry

DAY = datetime.date(2026, 7, 17)  # a Friday


def test_compare_bad_period_is_404(client, seed_categories):
    response = client.get("/compare/year")

    assert response.status_code == 404


def test_compare_day_no_params_shows_form(client, seed_categories):
    response = client.get("/compare/day")

    assert response.status_code == 200
    assert b'<form method="get"' in response.data
    assert response.data.count(b'type="date"') == 6
    assert b"compare-block" not in response.data


def test_compare_day_stacks_selected_days(client, seed_categories):
    other_day = DAY + datetime.timedelta(days=1)
    response = client.get(f"/compare/day?at={DAY.isoformat()}&at={other_day.isoformat()}")

    assert response.status_code == 200
    assert response.data.count(b'class="compare-block"') == 2
    assert response.data.count(b"single-day-bars") == 2
    # entry checkboxes should never appear on the calendar comparison
    assert b"checkbox" not in response.data


def test_compare_day_skips_invalid_dates(client, seed_categories):
    response = client.get(f"/compare/day?at=not-a-date&at={DAY.isoformat()}")

    assert response.status_code == 200
    assert response.data.count(b'class="compare-block"') == 1


def test_compare_week_stacks_seven_cell_grids(client, seed_categories):
    next_week = DAY + datetime.timedelta(days=7)
    response = client.get(f"/compare/week?at={DAY.isoformat()}&at={next_week.isoformat()}")

    assert response.status_code == 200
    assert response.data.count(b'class="compare-block"') == 2
    assert response.data.count(b'class="day-cell"') == 14


def test_compare_week_reflects_entries(client, engine, seed_categories):
    from activity_tracker.db import make_session_factory

    activity_id = seed_categories["home"].activities[0].id
    session_factory = make_session_factory(engine)
    with session_factory() as session:
        session.add(Entry(activity_id=activity_id, entry_date=DAY))
        session.commit()

    response = client.get(f"/compare/week?at={DAY.isoformat()}")

    assert response.status_code == 200
    assert b"Week total: 1" in response.data


def test_compare_month_stacks_month_grids(client, seed_categories):
    response = client.get(f"/compare/month?at=2026-07&at=2026-06")

    assert response.status_code == 200
    assert response.data.count(b'class="compare-block"') == 2
    assert b"July 2026" in response.data
    assert b"June 2026" in response.data


def test_compare_month_no_params_shows_month_inputs(client, seed_categories):
    response = client.get("/compare/month")

    assert response.status_code == 200
    assert response.data.count(b'type="month"') == 6
