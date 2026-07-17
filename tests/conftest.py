import pytest
from sqlalchemy import create_engine

from activity_tracker.app import create_app
from activity_tracker.config import Config
from activity_tracker.db import make_session_factory
from activity_tracker.models import Base


@pytest.fixture
def engine():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return engine


@pytest.fixture
def db_session(engine):
    Session = make_session_factory(engine)
    with Session() as session:
        yield session


@pytest.fixture
def app():
    class TestConfig(Config):
        DATABASE_URL = "sqlite:///:memory:"

    return create_app(TestConfig)


@pytest.fixture
def client(app):
    return app.test_client()
