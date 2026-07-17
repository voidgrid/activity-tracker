import calendar
import datetime

from flask import Flask, abort, g, redirect, render_template, request, url_for

from activity_tracker.config import Config
from activity_tracker.db import make_engine, make_session_factory
from activity_tracker.models import Activity, Category, Entry
from activity_tracker.rollups import (
    CategoryScore,
    DaySummary,
    aggregate_categories,
    get_day_summary,
    get_range_summaries,
    total_score,
)

# Distinct per-category colors for calendar bars. Deliberately avoids
# yellow/red/green, which read as warning/status colors.
CATEGORY_COLORS = ["#4a7fd6", "#8a5fd6", "#2fa9a0", "#d64a9a"]

# Comparison view config, keyed by period.
COMPARE_PARTIALS = {"day": "_day_block.html", "week": "_week_block.html", "month": "_month_block.html"}
COMPARE_INPUT_TYPES = {"day": "date", "week": "date", "month": "month"}
COMPARE_FORM_SLOTS = 6


def max_category_score(summaries: list[DaySummary]) -> int:
    scores = [cs.score for s in summaries for cs in s.categories]
    return max(scores) if scores and max(scores) > 0 else 1


def max_score(category_scores: list[CategoryScore]) -> int:
    scores = [cs.score for cs in category_scores]
    return max(scores) if scores and max(scores) > 0 else 1


def create_app(config: type[Config] = Config) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config)

    engine = make_engine(config.DATABASE_URL)
    session_factory = make_session_factory(engine)

    def get_session():
        if "db_session" not in g:
            g.db_session = session_factory()
        return g.db_session

    @app.teardown_appcontext
    def close_session(exception=None):
        session = g.pop("db_session", None)
        if session is not None:
            session.close()

    @app.context_processor
    def inject_globals():
        return {
            "today": datetime.date.today(),
            "category_colors": CATEGORY_COLORS,
            "compare_form_slots": COMPARE_FORM_SLOTS,
        }

    def parse_date(date_str: str) -> datetime.date:
        try:
            return datetime.date.fromisoformat(date_str)
        except ValueError:
            abort(404)

    def entry_context(day: datetime.date) -> dict:
        session = get_session()
        categories = session.query(Category).order_by(Category.sort_order).all()
        checked_activity_ids = {
            e.activity_id
            for e in session.query(Entry).filter(Entry.entry_date == day)
        }
        summary = get_day_summary(session, day)
        return {
            "day": day,
            "categories": categories,
            "checked_activity_ids": checked_activity_ids,
            "summary": summary,
        }

    def week_bounds(day: datetime.date) -> tuple[datetime.date, datetime.date]:
        offset = (day.weekday() - app.config["WEEK_START"]) % 7
        start = day - datetime.timedelta(days=offset)
        return start, start + datetime.timedelta(days=6)

    def build_day_block(session, day: datetime.date) -> dict:
        summary = get_day_summary(session, day)
        return {
            "day": day,
            "summary": summary,
            "max_category_score": max_category_score([summary]),
        }

    def build_week_block(session, anchor: datetime.date) -> dict:
        start, end = week_bounds(anchor)
        summaries = get_range_summaries(session, start, end)
        rollup_categories = aggregate_categories(summaries)
        return {
            "start": start,
            "end": end,
            "summaries": summaries,
            "week_total": total_score(summaries),
            "max_category_score": max_category_score(summaries),
            "rollup_categories": rollup_categories,
            "rollup_max_score": max_score(rollup_categories),
        }

    def build_month_block(session, year: int, month: int) -> dict:
        start = datetime.date(year, month, 1)
        end = datetime.date(year, month, calendar.monthrange(year, month)[1])
        summaries = get_range_summaries(session, start, end)
        rollup_categories = aggregate_categories(summaries)
        return {
            "start": start,
            "end": end,
            "leading_blanks": range((start.weekday() - app.config["WEEK_START"]) % 7),
            "summaries": summaries,
            "month_total": total_score(summaries),
            "max_category_score": max_category_score(summaries),
            "rollup_categories": rollup_categories,
            "rollup_max_score": max_score(rollup_categories),
        }

    @app.get("/healthz")
    def healthz():
        with engine.connect():
            pass
        return {"status": "ok"}

    @app.get("/")
    def index():
        return redirect(url_for("entry_view", date_str=datetime.date.today().isoformat()))

    @app.get("/day/<date_str>")
    def day_view(date_str):
        day = parse_date(date_str)
        session = get_session()
        return render_template(
            "day.html",
            data=build_day_block(session, day),
            prev_day=day - datetime.timedelta(days=1),
            next_day=day + datetime.timedelta(days=1),
        )

    @app.get("/entry/<date_str>")
    def entry_view(date_str):
        day = parse_date(date_str)
        return render_template(
            "entry.html",
            prev_day=day - datetime.timedelta(days=1),
            next_day=day + datetime.timedelta(days=1),
            **entry_context(day),
        )

    @app.post("/entry/<date_str>/activities/<int:activity_id>/toggle")
    def toggle_activity(date_str, activity_id):
        day = parse_date(date_str)
        session = get_session()
        activity = session.get(Activity, activity_id)
        if activity is None:
            abort(404)

        existing = (
            session.query(Entry)
            .filter(Entry.entry_date == day, Entry.activity_id == activity_id)
            .one_or_none()
        )
        if existing is None:
            session.add(Entry(activity_id=activity_id, entry_date=day))
        else:
            session.delete(existing)
        session.commit()

        return render_template("_day_activities.html", **entry_context(day))

    @app.get("/week/<date_str>")
    def week_view(date_str):
        anchor = parse_date(date_str)
        session = get_session()
        data = build_week_block(session, anchor)
        return render_template(
            "week.html",
            data=data,
            prev_week=data["start"] - datetime.timedelta(days=7),
            next_week=data["start"] + datetime.timedelta(days=7),
        )

    @app.get("/month/<int:year>/<int:month>")
    def month_view(year, month):
        if not (1 <= month <= 12):
            abort(404)
        session = get_session()
        data = build_month_block(session, year, month)

        prev_year, prev_month = (year - 1, 12) if month == 1 else (year, month - 1)
        next_year, next_month = (year + 1, 1) if month == 12 else (year, month + 1)

        return render_template(
            "month.html",
            data=data,
            prev_year=prev_year,
            prev_month=prev_month,
            next_year=next_year,
            next_month=next_month,
        )

    @app.get("/compare/<period>")
    def compare_view(period):
        if period not in COMPARE_PARTIALS:
            abort(404)

        session = get_session()
        raw_values = [v for v in request.args.getlist("at") if v]
        blocks = []

        if period == "day":
            for value in raw_values:
                try:
                    day = datetime.date.fromisoformat(value)
                except ValueError:
                    continue
                block = build_day_block(session, day)
                block["heading"] = day.strftime("%A, %B %-d, %Y")
                block["detail_url"] = url_for("day_view", date_str=day.isoformat())
                blocks.append(block)
        elif period == "week":
            for value in raw_values:
                try:
                    anchor = datetime.date.fromisoformat(value)
                except ValueError:
                    continue
                block = build_week_block(session, anchor)
                block["heading"] = (
                    f"{block['start'].strftime('%b %-d')} – {block['end'].strftime('%b %-d, %Y')}"
                )
                block["detail_url"] = url_for("week_view", date_str=block["start"].isoformat())
                blocks.append(block)
        else:
            for value in raw_values:
                try:
                    parsed = datetime.datetime.strptime(value, "%Y-%m")
                except ValueError:
                    continue
                block = build_month_block(session, parsed.year, parsed.month)
                block["heading"] = block["start"].strftime("%B %Y")
                block["detail_url"] = url_for(
                    "month_view", year=block["start"].year, month=block["start"].month
                )
                blocks.append(block)

        return render_template(
            "compare.html",
            period=period,
            input_type=COMPARE_INPUT_TYPES[period],
            block_partial=COMPARE_PARTIALS[period],
            blocks=blocks,
            selected=raw_values,
        )

    return app
