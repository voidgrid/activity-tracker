from __future__ import annotations

import calendar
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


def week_bounds(day: datetime.date, week_start: int) -> tuple[datetime.date, datetime.date]:
    """The (Monday-equivalent start, end) of the week containing `day`, per
    week_start (0=Monday..6=Sunday, matches Config.WEEK_START)."""
    offset = (day.weekday() - week_start) % 7
    start = day - datetime.timedelta(days=offset)
    return start, start + datetime.timedelta(days=6)


def month_bounds(year: int, month: int) -> tuple[datetime.date, datetime.date]:
    start = datetime.date(year, month, 1)
    return start, datetime.date(year, month, calendar.monthrange(year, month)[1])


def _period_bounds(
    period_start: datetime.date, granularity: str, week_start: int
) -> tuple[datetime.date, datetime.date]:
    if granularity == "day":
        return period_start, period_start
    if granularity == "week":
        return week_bounds(period_start, week_start)
    return month_bounds(period_start.year, period_start.month)


def _previous_period_start(
    period_start: datetime.date, granularity: str
) -> datetime.date:
    if granularity == "day":
        return period_start - datetime.timedelta(days=1)
    if granularity == "week":
        return period_start - datetime.timedelta(days=7)
    year, month = (period_start.year - 1, 12) if period_start.month == 1 else (period_start.year, period_start.month - 1)
    return datetime.date(year, month, 1)


def _period_label(period_start: datetime.date, granularity: str, week_start: int) -> str:
    if granularity == "day":
        return period_start.strftime("%b %-d, %Y")
    if granularity == "week":
        _, end = week_bounds(period_start, week_start)
        if period_start.month == end.month:
            return f"{period_start.strftime('%b %-d')}–{end.strftime('%-d, %Y')}"
        return f"{period_start.strftime('%b %-d')} – {end.strftime('%b %-d, %Y')}"
    return period_start.strftime("%B %Y")


def _period_starts_for_days(
    days: list[datetime.date], granularity: str, week_start: int
) -> list[datetime.date]:
    """Distinct period-start dates (ascending) covering the given days."""
    if granularity == "day":
        return sorted(set(days))
    if granularity == "week":
        starts = {week_bounds(d, week_start)[0] for d in days}
    else:
        starts = {datetime.date(d.year, d.month, 1) for d in days}
    return sorted(starts)


@dataclass
class SymptomGridCell:
    occurred: bool
    # set iff occurred: the anchor date of the previous period this action
    # was checked in, for building a link (day/week/month view as appropriate).
    period_start: datetime.date | None
    label: str | None


@dataclass
class SymptomGridRow:
    period_start: datetime.date
    label: str
    action_cells: list[SymptomGridCell]  # aligned with SymptomGrid.action_names
    previous_period_total: int


@dataclass
class SymptomGrid:
    symptom_name: str
    action_names: list[str]
    rows: list[SymptomGridRow]


def get_symptom_grids(
    session: Session,
    symptom_names: list[str],
    action_names: list[str],
    granularity: str = "day",
    week_start: int = 0,
) -> list[SymptomGrid]:
    """One grid per symptom (in `symptom_names` order), one row per period it
    was checked in, one column per action in `action_names` (every action is
    compared against every symptom). A cell is set when that action was
    checked at all during the period immediately before the row's period
    (previous day/week/month, matching `granularity`), linking to that
    previous period. Each row also carries the previous period's total score
    (scored categories only). A grid is always produced for every symptom,
    even ones with zero checked days (empty `rows`), so nothing silently
    drops off the page."""
    grids = []
    for symptom_name in symptom_names:
        symptom = session.scalar(select(Activity).where(Activity.name == symptom_name))
        checked_days = (
            sorted(session.scalars(select(Entry.entry_date).where(Entry.activity_id == symptom.id)))
            if symptom is not None
            else []
        )

        action_day_sets = []
        for action_name in action_names:
            action = session.scalar(select(Activity).where(Activity.name == action_name))
            days = (
                set(session.scalars(select(Entry.entry_date).where(Entry.activity_id == action.id)))
                if action is not None
                else set()
            )
            action_day_sets.append(days)

        rows = []
        for period_start in _period_starts_for_days(checked_days, granularity, week_start):
            prev_start = _previous_period_start(period_start, granularity)
            prev_range_start, prev_range_end = _period_bounds(prev_start, granularity, week_start)

            cells = []
            for days in action_day_sets:
                occurred = any(prev_range_start <= d <= prev_range_end for d in days)
                cells.append(
                    SymptomGridCell(
                        occurred=occurred,
                        period_start=prev_start if occurred else None,
                        label=_period_label(prev_start, granularity, week_start) if occurred else None,
                    )
                )

            previous_period_total = total_score(
                get_range_summaries(session, prev_range_start, prev_range_end)
            )
            rows.append(
                SymptomGridRow(
                    period_start=period_start,
                    label=_period_label(period_start, granularity, week_start),
                    action_cells=cells,
                    previous_period_total=previous_period_total,
                )
            )
        grids.append(SymptomGrid(symptom_name=symptom_name, action_names=action_names, rows=rows))
    return grids


@dataclass
class StreakResult:
    activity_name: str
    total_checked_days: int
    last_checked: datetime.date | None  # None iff never checked
    current_gap_days: int | None  # days since last_checked (0 if checked today); None iff never checked
    longest_gap_days: int  # longest run of consecutive unchecked days, including the current one
    current_run_days: int  # consecutive days checked, ending today (0 if not checked today)
    longest_run_days: int  # longest run of consecutive days checked, ever


def _streak_result(name: str, checked_days: list[datetime.date], today: datetime.date) -> StreakResult:
    if not checked_days:
        return StreakResult(
            activity_name=name,
            total_checked_days=0,
            last_checked=None,
            current_gap_days=None,
            longest_gap_days=0,
            current_run_days=0,
            longest_run_days=0,
        )

    checked_set = set(checked_days)

    longest_run = run = 1
    for prev, cur in zip(checked_days, checked_days[1:]):
        run = run + 1 if (cur - prev).days == 1 else 1
        longest_run = max(longest_run, run)

    current_run = 0
    d = today
    while d in checked_set:
        current_run += 1
        d -= datetime.timedelta(days=1)

    last_checked = checked_days[-1]
    current_gap = (today - last_checked).days

    longest_gap = current_gap
    for prev, cur in zip(checked_days, checked_days[1:]):
        longest_gap = max(longest_gap, (cur - prev).days - 1)

    return StreakResult(
        activity_name=name,
        total_checked_days=len(checked_days),
        last_checked=last_checked,
        current_gap_days=current_gap,
        longest_gap_days=longest_gap,
        current_run_days=current_run,
        longest_run_days=longest_run,
    )


def get_status_streaks(
    session: Session, today: datetime.date | None = None
) -> list[StreakResult]:
    """Current/longest consecutive-day streaks (checked and unchecked) for
    every status activity, including ones never checked (all-zero result, so
    nothing silently drops off the page). Order matches category/activity
    sort order."""
    today = today or datetime.date.today()
    results = []
    for activity in _ordered_status_activities(session):
        checked_days = sorted(
            session.scalars(select(Entry.entry_date).where(Entry.activity_id == activity.id))
        )
        results.append(_streak_result(activity.name, checked_days, today))
    return results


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
