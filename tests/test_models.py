import datetime

import pytest
from sqlalchemy.exc import IntegrityError

from activity_tracker.models import Activity, Category, Entry


def test_create_category_with_activities(db_session):
    category = Category(name="Home", sort_order=0)
    category.activities.append(Activity(name="Morning Routine", score=1, sort_order=0))
    db_session.add(category)
    db_session.commit()

    fetched = db_session.query(Category).filter_by(name="Home").one()
    assert len(fetched.activities) == 1
    assert fetched.activities[0].name == "Morning Routine"
    assert fetched.activities[0].is_active is True


def test_entry_links_to_activity(db_session):
    category = Category(name="Exercise", sort_order=0)
    activity = Activity(name="Walked the Dog", score=2, sort_order=0)
    category.activities.append(activity)
    db_session.add(category)
    db_session.commit()

    entry = Entry(activity=activity, entry_date=datetime.date(2026, 7, 17))
    db_session.add(entry)
    db_session.commit()

    fetched = db_session.query(Entry).one()
    assert fetched.activity.name == "Walked the Dog"


def test_entry_unique_per_activity_date(db_session):
    category = Category(name="Exercise", sort_order=0)
    activity = Activity(name="Walked the Dog", score=2, sort_order=0)
    category.activities.append(activity)
    db_session.add(category)
    db_session.commit()

    entry_date = datetime.date(2026, 7, 17)
    db_session.add(Entry(activity=activity, entry_date=entry_date))
    db_session.commit()

    db_session.add(Entry(activity=activity, entry_date=entry_date))
    with pytest.raises(IntegrityError):
        db_session.commit()
