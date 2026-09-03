import calendar
import datetime

from flask import Flask, abort, g, redirect, render_template, request, url_for
from sqlalchemy import func

from activity_tracker.config import Config
from activity_tracker.db import make_engine, make_session_factory
from activity_tracker.models import Activity, Category, Entry, Insight, InsightRule
from activity_tracker.rollups import (
    CategoryScore,
    DaySummary,
    aggregate_categories,
    get_day_summary,
    get_insight_grids,
    get_range_summaries,
    get_status_streaks,
    get_window_insight_grids,
    total_score,
)
from activity_tracker.rollups import week_bounds as _week_bounds

# Distinct per-category colors for calendar bars. Deliberately avoids
# yellow/red/green, which read as warning/status colors.
CATEGORY_COLORS = ["#4a7fd6", "#8a5fd6", "#2fa9a0", "#d64a9a"]

INSIGHT_DIRECTIONS = ("before", "after", "same")

INSIGHT_GRANULARITIES = ("day", "week", "month")

# Comparison view config, keyed by period.
COMPARE_PARTIALS = {"day": "_day_block.html", "week": "_week_block.html", "month": "_month_block.html"}
COMPARE_PICKER_PARTIALS = {
    "day": "_compare_picker_days.html",
    "week": "_compare_picker_days.html",
    "month": "_compare_picker_months.html",
}


def toggle_at(values: list[str], value: str) -> list[str]:
    if value in values:
        return [v for v in values if v != value]
    return values + [value]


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
        return {"today": datetime.date.today(), "category_colors": CATEGORY_COLORS}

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
        return _week_bounds(day, app.config["WEEK_START"])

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

    def parse_view_month(value: str | None) -> tuple[int, int]:
        if value:
            try:
                parsed = datetime.datetime.strptime(value, "%Y-%m")
                return parsed.year, parsed.month
            except ValueError:
                pass
        today = datetime.date.today()
        return today.year, today.month

    def parse_view_year(value: str | None) -> int:
        if value:
            try:
                return int(value)
            except ValueError:
                pass
        return datetime.date.today().year

    def build_day_week_picker(
        period: str, view_year: int, view_month: int, at_values: list[str]
    ) -> dict:
        start = datetime.date(view_year, view_month, 1)
        days_in_month = calendar.monthrange(view_year, view_month)[1]
        leading_blanks = range((start.weekday() - app.config["WEEK_START"]) % 7)

        cells = []
        for day_num in range(1, days_in_month + 1):
            day = datetime.date(view_year, view_month, day_num)
            value = week_bounds(day)[0].isoformat() if period == "week" else day.isoformat()
            toggle_url = url_for(
                "compare_view",
                period=period,
                at=toggle_at(at_values, value),
                view=f"{view_year:04d}-{view_month:02d}",
            )
            cells.append({"day": day, "selected": value in at_values, "toggle_url": toggle_url})

        prev_year, prev_month = (view_year - 1, 12) if view_month == 1 else (view_year, view_month - 1)
        next_year, next_month = (view_year + 1, 1) if view_month == 12 else (view_year, view_month + 1)
        return {
            "start": start,
            "leading_blanks": leading_blanks,
            "cells": cells,
            "prev_view_url": url_for(
                "compare_view", period=period, at=at_values, view=f"{prev_year:04d}-{prev_month:02d}"
            ),
            "next_view_url": url_for(
                "compare_view", period=period, at=at_values, view=f"{next_year:04d}-{next_month:02d}"
            ),
        }

    def build_month_picker(view_year: int, at_values: list[str]) -> dict:
        cells = []
        for month_num in range(1, 13):
            value = f"{view_year:04d}-{month_num:02d}"
            toggle_url = url_for(
                "compare_view", period="month", at=toggle_at(at_values, value), view=str(view_year)
            )
            cells.append(
                {
                    "label": datetime.date(view_year, month_num, 1).strftime("%B"),
                    "selected": value in at_values,
                    "toggle_url": toggle_url,
                }
            )
        return {
            "year": view_year,
            "cells": cells,
            "prev_view_url": url_for(
                "compare_view", period="month", at=at_values, view=str(view_year - 1)
            ),
            "next_view_url": url_for(
                "compare_view", period="month", at=at_values, view=str(view_year + 1)
            ),
        }

    @app.get("/healthz")
    def healthz():
        with engine.connect():
            pass
        return {"status": "ok"}

    @app.get("/service-worker.js")
    def service_worker():
        # Served at the root path (not /static/...) so its default scope is
        # "/" — a service worker's max scope is the directory it's served
        # from, and the app's manifest start_url/scope is "/".
        return app.send_static_file("service-worker.js")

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
            **entry_context(day),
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

        if period == "week":
            # Normalize every `at` value to its week's Monday-anchor so an
            # arbitrary in-week date (e.g. from /week/<date> semantics) and
            # the picker's own anchor-based toggle links always agree on
            # what "this week is selected" means.
            seen = set()
            normalized = []
            for value in raw_values:
                try:
                    anchor = week_bounds(datetime.date.fromisoformat(value))[0].isoformat()
                except ValueError:
                    continue
                if anchor not in seen:
                    seen.add(anchor)
                    normalized.append(anchor)
            raw_values = normalized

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

        if period == "month":
            picker = build_month_picker(parse_view_year(request.args.get("view")), raw_values)
        else:
            view_year, view_month = parse_view_month(request.args.get("view"))
            picker = build_day_week_picker(period, view_year, view_month, raw_values)

        return render_template(
            "compare.html",
            period=period,
            block_partial=COMPARE_PARTIALS[period],
            picker_partial=COMPARE_PICKER_PARTIALS[period],
            picker=picker,
            blocks=blocks,
        )

    def all_categories(session) -> list[Category]:
        return session.query(Category).order_by(Category.sort_order).all()

    def move_sort_order(session, items: list, item, direction: str) -> None:
        """Swap item's sort_order with its neighbor in the given direction
        within the already-ordered `items` list. A no-op at either edge."""
        if direction not in ("up", "down"):
            abort(400)
        index = items.index(item)
        neighbor_index = index - 1 if direction == "up" else index + 1
        if 0 <= neighbor_index < len(items):
            neighbor = items[neighbor_index]
            item.sort_order, neighbor.sort_order = neighbor.sort_order, item.sort_order
            session.commit()

    def parse_target(
        session, value: str | None, allow_score: bool = False
    ) -> tuple[int | None, int | None, bool]:
        """Parse an "activity:<id>", "category:<id>", or (leg predictors
        only, when allow_score) "score:total"/"score:<category_id>" select
        value into (activity_id, category_id, is_score). For a score value
        activity_id is None and category_id is None (app-wide total across
        every scored category) or a scored category id (just that category's
        score). Aborts 400 on anything malformed or unknown, or on a score
        value when allow_score is False (a focus target can't be a score)."""
        if not value or ":" not in value:
            abort(400)
        kind, _, raw_id = value.partition(":")
        if kind == "score":
            if not allow_score:
                abort(400)
            if raw_id == "total":
                return None, None, True
            try:
                category_id = int(raw_id)
            except ValueError:
                abort(400)
            category = session.get(Category, category_id)
            if category is None or category.is_status:
                abort(400)
            return None, category_id, True
        try:
            target_id = int(raw_id)
        except ValueError:
            abort(400)
        if kind == "activity":
            if session.get(Activity, target_id) is None:
                abort(400)
            return target_id, None, False
        if kind == "category":
            if session.get(Category, target_id) is None:
                abort(400)
            return None, target_id, False
        abort(400)

    def same_target(
        a_activity_id: int | None, a_category_id: int | None,
        b_activity_id: int | None, b_category_id: int | None,
        a_score: bool = False, b_score: bool = False,
    ) -> bool:
        """True if both (activity_id, category_id) pairs refer to the same
        activity or the same category. A score predictor is its own kind of
        thing and never equals a focus (which can't be a score)."""
        if a_score or b_score:
            return False
        if a_activity_id is not None and a_activity_id == b_activity_id:
            return True
        return a_category_id is not None and a_category_id == b_category_id

    @app.get("/activities")
    def activities_view():
        session = get_session()
        return render_template("activities.html", categories=all_categories(session))

    @app.post("/activities/<int:activity_id>/score")
    def update_activity_score(activity_id):
        session = get_session()
        activity = session.get(Activity, activity_id)
        if activity is None:
            abort(404)

        try:
            score = int(request.form["score"])
        except (KeyError, ValueError):
            abort(400)
        if score < 0:
            abort(400)

        activity.score = score
        session.commit()

        return render_template("_activities_list.html", categories=all_categories(session))

    @app.post("/activities/<int:activity_id>/rename")
    def rename_activity(activity_id):
        session = get_session()
        activity = session.get(Activity, activity_id)
        if activity is None:
            abort(404)

        name = (request.form.get("name") or "").strip()
        if not name:
            abort(400)

        activity.name = name
        session.commit()

        return render_template("_activities_list.html", categories=all_categories(session))

    @app.post("/activities/<int:activity_id>/category")
    def move_activity_category(activity_id):
        session = get_session()
        activity = session.get(Activity, activity_id)
        if activity is None:
            abort(404)

        try:
            category_id = int(request.form["category_id"])
        except (KeyError, ValueError):
            abort(400)
        if session.get(Category, category_id) is None:
            abort(400)

        activity.category_id = category_id
        session.commit()

        return render_template("_activities_list.html", categories=all_categories(session))

    @app.post("/activities/<int:activity_id>/toggle-active")
    def toggle_activity_active(activity_id):
        session = get_session()
        activity = session.get(Activity, activity_id)
        if activity is None:
            abort(404)

        activity.is_active = not activity.is_active
        session.commit()

        return render_template("_activities_list.html", categories=all_categories(session))

    @app.post("/activities")
    def create_activity():
        session = get_session()

        name = (request.form.get("name") or "").strip()
        if not name:
            abort(400)
        try:
            category_id = int(request.form["category_id"])
        except (KeyError, ValueError):
            abort(400)
        category = session.get(Category, category_id)
        if category is None:
            abort(400)

        if category.is_status:
            score = 0
        else:
            try:
                score = int(request.form.get("score", 0))
            except ValueError:
                abort(400)
            if score < 0:
                abort(400)

        max_sort_order = session.query(func.max(Activity.sort_order)).filter(
            Activity.category_id == category_id
        ).scalar()
        session.add(
            Activity(
                name=name,
                score=score,
                category_id=category_id,
                sort_order=(max_sort_order or 0) + 1,
            )
        )
        session.commit()

        return render_template("_activities_list.html", categories=all_categories(session))

    @app.post("/categories")
    def create_category():
        session = get_session()

        name = (request.form.get("name") or "").strip()
        if not name:
            abort(400)
        if session.query(Category).filter(Category.name == name).one_or_none() is not None:
            abort(400)
        is_status = request.form.get("is_status") == "on"

        max_sort_order = session.query(func.max(Category.sort_order)).scalar()
        session.add(Category(name=name, is_status=is_status, sort_order=(max_sort_order or 0) + 1))
        session.commit()

        return render_template("_activities_list.html", categories=all_categories(session))

    @app.post("/categories/<int:category_id>/rename")
    def rename_category(category_id):
        session = get_session()
        category = session.get(Category, category_id)
        if category is None:
            abort(404)

        name = (request.form.get("name") or "").strip()
        if not name:
            abort(400)
        existing = session.query(Category).filter(Category.name == name, Category.id != category_id).one_or_none()
        if existing is not None:
            abort(400)

        category.name = name
        session.commit()

        return render_template("_activities_list.html", categories=all_categories(session))

    @app.post("/categories/<int:category_id>/move")
    def move_category(category_id):
        session = get_session()
        category = session.get(Category, category_id)
        if category is None:
            abort(404)

        categories = all_categories(session)
        move_sort_order(session, categories, category, request.form.get("direction", ""))

        return render_template("_activities_list.html", categories=all_categories(session))

    @app.get("/insights")
    def insights_view():
        granularity = request.args.get("granularity", "day")
        if granularity not in INSIGHT_GRANULARITIES:
            abort(404)

        session = get_session()
        insights = session.query(Insight).order_by(Insight.sort_order).all()
        classic_grids = iter(
            get_insight_grids(
                session,
                [i for i in insights if not i.is_window],
                granularity,
                app.config["WEEK_START"],
            )
        )
        window_grids = iter(
            get_window_insight_grids(session, [i for i in insights if i.is_window])
        )
        # Re-interleave both kinds back into the insights' own sort order.
        sections = [
            ("window", next(window_grids)) if i.is_window else ("classic", next(classic_grids))
            for i in insights
        ]
        streaks = get_status_streaks(session)
        return render_template(
            "insights.html",
            granularity=granularity,
            sections=sections,
            streaks=streaks,
        )

    def status_activities(session) -> list[Activity]:
        return (
            session.query(Activity)
            .join(Category, Activity.category_id == Category.id)
            .filter(Category.is_status.is_(True))
            .order_by(Category.sort_order, Activity.sort_order)
            .all()
        )

    def insight_rules_context(session) -> dict:
        categories = all_categories(session)
        return {
            "insights": session.query(Insight).order_by(Insight.sort_order).all(),
            "categories": categories,
            "status_activities": status_activities(session),
            "scored_categories": [c for c in categories if not c.is_status],
        }

    @app.get("/insights/rules")
    def insight_rules_view():
        session = get_session()
        return render_template("insight_rules.html", **insight_rules_context(session))

    @app.post("/insights/rules")
    def create_insight():
        session = get_session()

        name = (request.form.get("name") or "").strip()
        if not name:
            abort(400)
        if session.query(Insight).filter(Insight.name == name).one_or_none() is not None:
            abort(400)

        max_sort_order = session.query(func.max(Insight.sort_order)).scalar()
        next_sort_order = (max_sort_order or 0) + 1

        raw_window = (request.form.get("window_days") or "").strip()
        if raw_window:
            # "Activity window" insight: name + window length only; symptoms
            # and scope categories are picked on the insight's card after.
            try:
                window_days = int(raw_window)
            except ValueError:
                abort(400)
            if window_days < 1:
                abort(400)
            session.add(Insight(name=name, window_days=window_days, sort_order=next_sort_order))
            session.commit()
            return render_template("_insight_rules_list.html", **insight_rules_context(session))

        focus_activity_id, focus_category_id, _ = parse_target(session, request.form.get("focus_target"))
        focus_negate = request.form.get("focus_negate") == "on"
        session.add(
            Insight(
                name=name,
                focus_activity_id=focus_activity_id,
                focus_category_id=focus_category_id,
                focus_negate=focus_negate,
                sort_order=next_sort_order,
            )
        )
        session.commit()

        return render_template("_insight_rules_list.html", **insight_rules_context(session))

    @app.post("/insights/rules/<int:insight_id>/delete")
    def delete_insight(insight_id):
        session = get_session()
        insight = session.get(Insight, insight_id)
        if insight is None:
            abort(404)

        session.delete(insight)
        session.commit()

        return render_template("_insight_rules_list.html", **insight_rules_context(session))

    @app.post("/insights/rules/<int:insight_id>/rename")
    def rename_insight(insight_id):
        session = get_session()
        insight = session.get(Insight, insight_id)
        if insight is None:
            abort(404)

        name = (request.form.get("name") or "").strip()
        if not name:
            abort(400)
        existing = session.query(Insight).filter(Insight.name == name, Insight.id != insight_id).one_or_none()
        if existing is not None:
            abort(400)

        insight.name = name
        session.commit()

        return render_template("_insight_rules_list.html", **insight_rules_context(session))

    @app.post("/insights/rules/<int:insight_id>/focus")
    def change_insight_focus(insight_id):
        session = get_session()
        insight = session.get(Insight, insight_id)
        if insight is None:
            abort(404)

        focus_activity_id, focus_category_id, _ = parse_target(session, request.form.get("focus_target"))
        if any(
            same_target(
                focus_activity_id, focus_category_id,
                rule.predictor_activity_id, rule.predictor_category_id,
                b_score=rule.predictor_score,
            )
            for rule in insight.rules
        ):
            abort(400)

        insight.focus_activity_id = focus_activity_id
        insight.focus_category_id = focus_category_id
        for rule in insight.rules:
            rule.target_activity_id = focus_activity_id
        session.commit()

        return render_template("_insight_rules_list.html", **insight_rules_context(session))

    @app.post("/insights/rules/<int:insight_id>/focus-negate")
    def toggle_insight_focus_negate(insight_id):
        session = get_session()
        insight = session.get(Insight, insight_id)
        if insight is None:
            abort(404)

        insight.focus_negate = not insight.focus_negate
        session.commit()

        return render_template("_insight_rules_list.html", **insight_rules_context(session))

    @app.post("/insights/rules/<int:insight_id>/move")
    def move_insight(insight_id):
        session = get_session()
        insight = session.get(Insight, insight_id)
        if insight is None:
            abort(404)

        insights = session.query(Insight).order_by(Insight.sort_order).all()
        move_sort_order(session, insights, insight, request.form.get("direction", ""))

        return render_template("_insight_rules_list.html", **insight_rules_context(session))

    @app.post("/insights/rules/<int:insight_id>/window")
    def set_insight_window_days(insight_id):
        session = get_session()
        insight = session.get(Insight, insight_id)
        if insight is None:
            abort(404)

        raw = (request.form.get("window_days") or "").strip()
        if raw == "":
            insight.window_days = None
        else:
            try:
                value = int(raw)
            except ValueError:
                abort(400)
            if value < 0:
                abort(400)
            # 0 clears it (converts the insight back to a leg-based one).
            insight.window_days = value or None
        session.commit()

        return render_template("_insight_rules_list.html", **insight_rules_context(session))

    @app.post("/insights/rules/<int:insight_id>/symptoms/<int:activity_id>")
    def toggle_insight_symptom(insight_id, activity_id):
        session = get_session()
        insight = session.get(Insight, insight_id)
        if insight is None:
            abort(404)
        activity = session.get(Activity, activity_id)
        if activity is None:
            abort(404)

        if activity in insight.symptom_activities:
            insight.symptom_activities.remove(activity)
        else:
            insight.symptom_activities.append(activity)
        session.commit()

        return render_template("_insight_rules_list.html", **insight_rules_context(session))

    @app.post("/insights/rules/<int:insight_id>/window-categories/<int:category_id>")
    def toggle_insight_window_category(insight_id, category_id):
        session = get_session()
        insight = session.get(Insight, insight_id)
        if insight is None:
            abort(404)
        category = session.get(Category, category_id)
        if category is None:
            abort(404)

        if category in insight.window_categories:
            insight.window_categories.remove(category)
        else:
            insight.window_categories.append(category)
        session.commit()

        return render_template("_insight_rules_list.html", **insight_rules_context(session))

    @app.post("/insights/rules/<int:insight_id>/legs")
    def create_insight_rule(insight_id):
        session = get_session()
        insight = session.get(Insight, insight_id)
        if insight is None:
            abort(404)

        predictor_activity_id, predictor_category_id, predictor_score = parse_target(
            session, request.form.get("predictor_target"), allow_score=True
        )
        direction = request.form.get("direction")
        if direction not in INSIGHT_DIRECTIONS:
            abort(400)
        if same_target(
            predictor_activity_id, predictor_category_id,
            insight.focus_activity_id, insight.focus_category_id,
            a_score=predictor_score,
        ):
            abort(400)

        existing = (
            session.query(InsightRule)
            .filter(
                InsightRule.insight_id == insight_id,
                InsightRule.predictor_activity_id == predictor_activity_id,
                InsightRule.predictor_category_id == predictor_category_id,
                InsightRule.predictor_score == predictor_score,
                InsightRule.direction == direction,
            )
            .one_or_none()
        )
        if existing is None:
            max_sort_order = session.query(func.max(InsightRule.sort_order)).filter(
                InsightRule.insight_id == insight_id
            ).scalar()
            session.add(
                InsightRule(
                    insight_id=insight_id,
                    target_activity_id=insight.focus_activity_id,
                    predictor_activity_id=predictor_activity_id,
                    predictor_category_id=predictor_category_id,
                    predictor_score=predictor_score,
                    direction=direction,
                    sort_order=(max_sort_order or 0) + 1,
                )
            )
            session.commit()

        return render_template("_insight_rules_list.html", **insight_rules_context(session))

    @app.post("/insights/rules/<int:insight_id>/legs/<int:rule_id>/delete")
    def delete_insight_rule(insight_id, rule_id):
        session = get_session()
        rule = session.get(InsightRule, rule_id)
        if rule is None or rule.insight_id != insight_id:
            abort(404)

        session.delete(rule)
        session.commit()

        return render_template("_insight_rules_list.html", **insight_rules_context(session))

    @app.post("/insights/rules/<int:insight_id>/legs/<int:rule_id>/direction")
    def update_insight_rule_direction(insight_id, rule_id):
        session = get_session()
        rule = session.get(InsightRule, rule_id)
        if rule is None or rule.insight_id != insight_id:
            abort(404)

        direction = request.form.get("direction")
        if direction not in INSIGHT_DIRECTIONS:
            abort(400)

        conflict = (
            session.query(InsightRule)
            .filter(
                InsightRule.insight_id == insight_id,
                InsightRule.predictor_activity_id == rule.predictor_activity_id,
                InsightRule.predictor_category_id == rule.predictor_category_id,
                InsightRule.predictor_score == rule.predictor_score,
                InsightRule.direction == direction,
                InsightRule.id != rule_id,
            )
            .one_or_none()
        )
        if conflict is not None:
            abort(400)

        rule.direction = direction
        session.commit()

        return render_template("_insight_rules_list.html", **insight_rules_context(session))

    @app.post("/insights/rules/<int:insight_id>/legs/<int:rule_id>/move")
    def move_insight_rule(insight_id, rule_id):
        session = get_session()
        rule = session.get(InsightRule, rule_id)
        if rule is None or rule.insight_id != insight_id:
            abort(404)

        rules = (
            session.query(InsightRule)
            .filter(InsightRule.insight_id == insight_id)
            .order_by(InsightRule.sort_order)
            .all()
        )
        move_sort_order(session, rules, rule, request.form.get("direction", ""))

        return render_template("_insight_rules_list.html", **insight_rules_context(session))

    return app
