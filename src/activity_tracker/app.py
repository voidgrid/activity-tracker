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
    get_day_status_colors,
    get_day_summary,
    get_insight_grids,
    get_range_status_colors,
    get_range_summaries,
    get_status_streaks,
    total_score,
)
from activity_tracker.rollups import week_bounds as _week_bounds

# Distinct per-category colors for calendar bars. Deliberately avoids
# yellow/red/green, which read as warning/status colors.
CATEGORY_COLORS = ["#4a7fd6", "#8a5fd6", "#2fa9a0", "#d64a9a"]

INSIGHT_DIRECTIONS = ("before", "after")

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


def status_background(colors: list[str]) -> str | None:
    if not colors:
        return None
    if len(colors) == 1:
        return colors[0]
    return f"linear-gradient(135deg, {', '.join(colors)})"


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
            "status_style": status_background(get_day_status_colors(session, day)),
        }

    def build_week_block(session, anchor: datetime.date) -> dict:
        start, end = week_bounds(anchor)
        summaries = get_range_summaries(session, start, end)
        rollup_categories = aggregate_categories(summaries)
        status_colors = get_range_status_colors(session, start, end)
        return {
            "start": start,
            "end": end,
            "summaries": summaries,
            "week_total": total_score(summaries),
            "max_category_score": max_category_score(summaries),
            "rollup_categories": rollup_categories,
            "rollup_max_score": max_score(rollup_categories),
            "status_styles": {
                day: status_background(colors) for day, colors in status_colors.items()
            },
        }

    def build_month_block(session, year: int, month: int) -> dict:
        start = datetime.date(year, month, 1)
        end = datetime.date(year, month, calendar.monthrange(year, month)[1])
        summaries = get_range_summaries(session, start, end)
        rollup_categories = aggregate_categories(summaries)
        status_colors = get_range_status_colors(session, start, end)
        return {
            "start": start,
            "end": end,
            "leading_blanks": range((start.weekday() - app.config["WEEK_START"]) % 7),
            "summaries": summaries,
            "month_total": total_score(summaries),
            "max_category_score": max_category_score(summaries),
            "rollup_categories": rollup_categories,
            "rollup_max_score": max_score(rollup_categories),
            "status_styles": {
                day: status_background(colors) for day, colors in status_colors.items()
            },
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

    def scored_categories(session) -> list[Category]:
        return (
            session.query(Category)
            .filter(Category.is_status.is_(False))
            .order_by(Category.sort_order)
            .all()
        )

    @app.get("/activities")
    def activities_view():
        session = get_session()
        return render_template("activities.html", categories=scored_categories(session))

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

        return render_template("_activities_list.html", categories=scored_categories(session))

    @app.get("/insights")
    def insights_view():
        granularity = request.args.get("granularity", "day")
        if granularity not in INSIGHT_GRANULARITIES:
            abort(404)

        session = get_session()
        insights = session.query(Insight).order_by(Insight.sort_order).all()
        insight_grids = get_insight_grids(session, insights, granularity, app.config["WEEK_START"])
        streaks = get_status_streaks(session)
        return render_template(
            "insights.html",
            granularity=granularity,
            insight_grids=insight_grids,
            streaks=streaks,
        )

    def all_categories(session) -> list[Category]:
        return session.query(Category).order_by(Category.sort_order).all()

    def insight_rules_context(session) -> dict:
        insights = session.query(Insight).order_by(Insight.sort_order).all()
        return {"insights": insights, "categories": all_categories(session)}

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
        try:
            focus_activity_id = int(request.form["focus_activity_id"])
        except (KeyError, ValueError):
            abort(400)
        if session.get(Activity, focus_activity_id) is None:
            abort(400)
        if session.query(Insight).filter(Insight.name == name).one_or_none() is not None:
            abort(400)

        max_sort_order = session.query(func.max(Insight.sort_order)).scalar()
        session.add(
            Insight(name=name, focus_activity_id=focus_activity_id, sort_order=(max_sort_order or 0) + 1)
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

    @app.post("/insights/rules/<int:insight_id>/legs")
    def create_insight_rule(insight_id):
        session = get_session()
        insight = session.get(Insight, insight_id)
        if insight is None:
            abort(404)

        try:
            predictor_activity_id = int(request.form["predictor_activity_id"])
        except (KeyError, ValueError):
            abort(400)
        direction = request.form.get("direction")
        if direction not in INSIGHT_DIRECTIONS:
            abort(400)
        if predictor_activity_id == insight.focus_activity_id:
            abort(400)
        if session.get(Activity, predictor_activity_id) is None:
            abort(400)

        existing = (
            session.query(InsightRule)
            .filter(
                InsightRule.insight_id == insight_id,
                InsightRule.predictor_activity_id == predictor_activity_id,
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

    return app
