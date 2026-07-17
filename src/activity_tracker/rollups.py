from __future__ import annotations

import datetime
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from activity_tracker.models import Activity, Category, Entry


@dataclass
class CategoryScore:
    category_id: int
    name: str
    score: int


@dataclass
class DaySummary:
    day: datetime.date
    total_score: int
    categories: list[CategoryScore]


def _ordered_categories(session: Session) -> list[Category]:
    """Scored categories only — status categories never appear in bars/roll-ups."""
    return list(
        session.scalars(
            select(Category).where(Category.is_status.is_(False)).order_by(Category.sort_order)
        )
    )


def _ordered_status_activities(session: Session) -> list[Activity]:
    return list(
        session.scalars(
            select(Activity)
            .join(Category, Activity.category_id == Category.id)
            .where(Category.is_status.is_(True))
            .order_by(Category.sort_order, Activity.sort_order)
        )
    )


def _scores_by_day_and_category(
    session: Session, start: datetime.date, end: datetime.date
) -> dict[datetime.date, dict[int, int]]:
    rows = session.execute(
        select(Entry.entry_date, Activity.category_id, func.sum(Activity.score))
        .join(Activity, Entry.activity_id == Activity.id)
        .where(Entry.entry_date >= start, Entry.entry_date <= end)
        .group_by(Entry.entry_date, Activity.category_id)
    ).all()

    result: dict[datetime.date, dict[int, int]] = {}
    for entry_date, category_id, total in rows:
        result.setdefault(entry_date, {})[category_id] = total
    return result


def get_range_summaries(
    session: Session, start: datetime.date, end: datetime.date
) -> list[DaySummary]:
    """One DaySummary per day in [start, end], zero-filled for categories/days with no entries."""
    categories = _ordered_categories(session)
    scores_by_day = _scores_by_day_and_category(session, start, end)

    summaries = []
    day = start
    while day <= end:
        day_scores = scores_by_day.get(day, {})
        category_scores = [
            CategoryScore(category_id=c.id, name=c.name, score=day_scores.get(c.id, 0))
            for c in categories
        ]
        summaries.append(
            DaySummary(
                day=day,
                total_score=sum(cs.score for cs in category_scores),
                categories=category_scores,
            )
        )
        day += datetime.timedelta(days=1)
    return summaries


def get_day_summary(session: Session, day: datetime.date) -> DaySummary:
    return get_range_summaries(session, day, day)[0]


def total_score(summaries: list[DaySummary]) -> int:
    return sum(s.total_score for s in summaries)


def get_range_status_colors(
    session: Session, start: datetime.date, end: datetime.date
) -> dict[datetime.date, list[str]]:
    """For each day in [start, end], the status_color of every checked status
    activity that day, in category/activity sort order (stable gradient direction).
    Days with no checked status activities are omitted."""
    status_activities = _ordered_status_activities(session)
    color_by_activity_id = {a.id: a.status_color for a in status_activities if a.status_color}
    if not color_by_activity_id:
        return {}
    order_by_activity_id = {a.id: i for i, a in enumerate(status_activities)}

    rows = session.execute(
        select(Entry.entry_date, Entry.activity_id)
        .where(
            Entry.activity_id.in_(color_by_activity_id.keys()),
            Entry.entry_date >= start,
            Entry.entry_date <= end,
        )
    ).all()

    by_day: dict[datetime.date, list[tuple[int, str]]] = {}
    for entry_date, activity_id in rows:
        by_day.setdefault(entry_date, []).append(
            (order_by_activity_id[activity_id], color_by_activity_id[activity_id])
        )
    return {day: [color for _, color in sorted(pairs)] for day, pairs in by_day.items()}


def get_day_status_colors(session: Session, day: datetime.date) -> list[str]:
    return get_range_status_colors(session, day, day).get(day, [])


def aggregate_categories(summaries: list[DaySummary]) -> list[CategoryScore]:
    """Per-category totals summed across every day in summaries, in category order."""
    if not summaries:
        return []

    totals: dict[int, CategoryScore] = {
        cs.category_id: CategoryScore(category_id=cs.category_id, name=cs.name, score=0)
        for cs in summaries[0].categories
    }
    for summary in summaries:
        for cs in summary.categories:
            totals[cs.category_id].score += cs.score
    return list(totals.values())
