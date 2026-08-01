import datetime

import pytest
from sqlalchemy.exc import IntegrityError

from activity_tracker.models import Activity, Category, Entry, Insight, InsightRule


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


def _seed_status_activities(db_session):
    category = Category(name="Status", sort_order=0, is_status=True)
    focus = Activity(name="Wanted to go back to bed", score=0, sort_order=0)
    predictor = Activity(name="Did too much", score=0, sort_order=1)
    category.activities.extend([focus, predictor])
    db_session.add(category)
    db_session.commit()
    return focus, predictor


def test_insight_unique_name(db_session):
    focus, _ = _seed_status_activities(db_session)

    db_session.add(Insight(name="My Insight", focus_activity_id=focus.id))
    db_session.commit()

    db_session.add(Insight(name="My Insight", focus_activity_id=focus.id))
    with pytest.raises(IntegrityError):
        db_session.commit()


def test_insight_rule_unique_per_insight_predictor_direction(db_session):
    focus, predictor = _seed_status_activities(db_session)
    insight = Insight(name="My Insight", focus_activity_id=focus.id)
    db_session.add(insight)
    db_session.commit()

    db_session.add(
        InsightRule(
            insight_id=insight.id,
            target_activity_id=focus.id,
            predictor_activity_id=predictor.id,
            direction="before",
        )
    )
    db_session.commit()

    db_session.add(
        InsightRule(
            insight_id=insight.id,
            target_activity_id=focus.id,
            predictor_activity_id=predictor.id,
            direction="before",
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()


def test_insight_rule_same_predictor_direction_different_negate_is_allowed(db_session):
    focus, predictor = _seed_status_activities(db_session)
    insight = Insight(name="My Insight", focus_activity_id=focus.id)
    db_session.add(insight)
    db_session.commit()

    db_session.add(
        InsightRule(
            insight_id=insight.id,
            target_activity_id=focus.id,
            predictor_activity_id=predictor.id,
            direction="before",
            negate=False,
        )
    )
    db_session.add(
        InsightRule(
            insight_id=insight.id,
            target_activity_id=focus.id,
            predictor_activity_id=predictor.id,
            direction="before",
            negate=True,
        )
    )
    db_session.commit()

    assert db_session.query(InsightRule).count() == 2


def test_insight_rule_unique_per_insight_predictor_direction_negate(db_session):
    focus, predictor = _seed_status_activities(db_session)
    insight = Insight(name="My Insight", focus_activity_id=focus.id)
    db_session.add(insight)
    db_session.commit()

    db_session.add(
        InsightRule(
            insight_id=insight.id,
            target_activity_id=focus.id,
            predictor_activity_id=predictor.id,
            direction="before",
            negate=True,
        )
    )
    db_session.commit()

    db_session.add(
        InsightRule(
            insight_id=insight.id,
            target_activity_id=focus.id,
            predictor_activity_id=predictor.id,
            direction="before",
            negate=True,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()


def test_insight_can_have_a_category_focus_instead_of_an_activity(db_session):
    category = Category(name="Out of the House", sort_order=0)
    category.activities.append(Activity(name="Short Trip", score=1, sort_order=0))
    db_session.add(category)
    db_session.commit()

    insight = Insight(name="Left the house", focus_category_id=category.id, focus_negate=True)
    db_session.add(insight)
    db_session.commit()

    fetched = db_session.query(Insight).filter_by(name="Left the house").one()
    assert fetched.focus_activity_id is None
    assert fetched.focus_category_id == category.id
    assert fetched.focus_negate is True


def test_insight_rule_can_have_a_category_predictor_instead_of_an_activity(db_session):
    focus, _ = _seed_status_activities(db_session)
    category = Category(name="Out of the House", sort_order=1)
    category.activities.append(Activity(name="Short Trip", score=1, sort_order=0))
    db_session.add(category)
    db_session.commit()

    insight = Insight(name="My Insight", focus_activity_id=focus.id)
    insight.rules.append(
        InsightRule(predictor_category_id=category.id, direction="before", negate=True)
    )
    db_session.add(insight)
    db_session.commit()

    [rule] = db_session.query(InsightRule).all()
    assert rule.predictor_activity_id is None
    assert rule.predictor_category_id == category.id


def test_deleting_insight_cascades_to_its_rules(db_session):
    focus, predictor = _seed_status_activities(db_session)
    insight = Insight(name="My Insight", focus_activity_id=focus.id)
    insight.rules.append(
        InsightRule(
            target_activity_id=focus.id, predictor_activity_id=predictor.id, direction="before"
        )
    )
    db_session.add(insight)
    db_session.commit()

    db_session.delete(insight)
    db_session.commit()

    assert db_session.query(InsightRule).count() == 0
