import os
from pathlib import Path

INSTANCE_DIR = Path(__file__).resolve().parent.parent.parent / "instance"


class Config:
    DATABASE_URL = os.environ.get(
        "DATABASE_URL", f"sqlite:///{INSTANCE_DIR / 'activity_tracker.db'}"
    )
    # 0 = Monday, 6 = Sunday (matches datetime.date.weekday()).
    WEEK_START = int(os.environ.get("WEEK_START", "0"))
