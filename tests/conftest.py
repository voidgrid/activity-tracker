import pytest
from sqlalchemy import create_engine

from activity_tracker.app import create_app
from activity_tracker.config import Config
from activity_tracker.db import make_session_factory
from activity_tracker.models import Activity, Base, Category


@pytest.fixture
def database_url(tmp_path):
    return f"sqlite:///{tmp_path / 'test.db'}"


@pytest.fixture
def engine(database_url):
    engine = create_engine(database_url)
    Base.metadata.create_all(engine)
    return engine


@pytest.fixture
def db_session(engine):
    Session = make_session_factory(engine)
    with Session() as session:
        yield session


@pytest.fixture
def app(database_url, engine):
    class TestConfig(Config):
        DATABASE_URL = database_url

    return create_app(TestConfig)


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def seed_categories(db_session):
    home = Category(name="Home", sort_order=0)
    home.activities.append(Activity(name="Morning Routine", score=1, sort_order=0))
    exercise = Category(name="Exercise", sort_order=1)
    exercise.activities.append(Activity(name="Walked the Dog", score=2, sort_order=0))
    db_session.add_all([home, exercise])
    db_session.commit()
    return {"home": home, "exercise": exercise}


@pytest.fixture
def seed_status_category(db_session):
    status = Category(name="Status", sort_order=2, is_status=True)
    status.activities.append(
        Activity(
            name="Wanted to go back to bed",
            score=0,
            sort_order=0,
            status_color="#80ffd9",
        )
    )
    status.activities.append(
        Activity(name="Did too much", score=0, sort_order=1, status_color="#ba6ffc")
    )
    db_session.add(status)
    db_session.commit()
    return status
