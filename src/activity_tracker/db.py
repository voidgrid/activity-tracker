from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from activity_tracker.config import Config


def make_engine(database_url: str | None = None):
    engine = create_engine(database_url or Config.DATABASE_URL)

    if engine.url.get_backend_name() == "sqlite":

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.close()

    return engine


def make_session_factory(engine):
    return sessionmaker(bind=engine, expire_on_commit=False)
