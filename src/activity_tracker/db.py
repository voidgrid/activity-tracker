from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from activity_tracker.config import Config


def make_engine(database_url: str | None = None):
    return create_engine(database_url or Config.DATABASE_URL)


def make_session_factory(engine):
    return sessionmaker(bind=engine, expire_on_commit=False)
