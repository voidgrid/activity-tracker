from flask import Flask

from activity_tracker.config import Config
from activity_tracker.db import make_engine


def create_app(config: type[Config] = Config) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config)

    engine = make_engine(config.DATABASE_URL)

    @app.get("/healthz")
    def healthz():
        with engine.connect():
            pass
        return {"status": "ok"}

    return app
