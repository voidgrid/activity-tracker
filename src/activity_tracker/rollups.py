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


@dataclass
class PatternGridRow:
    day: datetime.date
    # aligned with PatternGrid.follow_up_names — the next day's date if that
    # follow-up was checked then, else None.
    follow_up_days: list[datetime.date | None]


@dataclass
class PatternGrid:
    lead_in_name: str
    follow_up_names: list[str]
    rows: list[PatternGridRow]


def get_pattern_grids(
    session: Session, pairs: list[tuple[str, str]]
) -> list[PatternGrid]:
    """Group day-after pattern pairs by their lead-in activity: one grid per
    lead-in, one row per day it was checked, one column per follow-up activity
    it's compared against, cell = the next day's date if that follow-up was
    checked then, else None. Lead-ins with no checked days are omitted. Grid
    and column order follow first appearance in `pairs`."""
    follow_up_names_by_lead_in: dict[str, list[str]] = {}
    for lead_in_name, follow_up_name in pairs:
        follow_up_names_by_lead_in.setdefault(lead_in_name, []).append(follow_up_name)

    grids = []
    for lead_in_name, follow_up_names in follow_up_names_by_lead_in.items():
        lead_in = session.scalar(select(Activity).where(Activity.name == lead_in_name))
        if lead_in is None:
            continue
        checked_days = sorted(
            session.scalars(select(Entry.entry_date).where(Entry.activity_id == lead_in.id))
        )
        if not checked_days:
            continue

        follow_up_day_sets = []
        for follow_up_name in follow_up_names:
            follow_up = session.scalar(select(Activity).where(Activity.name == follow_up_name))
            days = (
                set(session.scalars(select(Entry.entry_date).where(Entry.activity_id == follow_up.id)))
                if follow_up is not None
                else set()
            )
            follow_up_day_sets.append(days)

        rows = []
        for day in checked_days:
            next_day = day + datetime.timedelta(days=1)
            rows.append(
                PatternGridRow(
                    day=day,
                    follow_up_days=[next_day if next_day in days else None for days in follow_up_day_sets],
                )
            )
        grids.append(PatternGrid(lead_in_name=lead_in_name, follow_up_names=follow_up_names, rows=rows))
    return grids


@dataclass
class StreakResult:
    activity_name: str
    total_checked_days: int
    last_checked: datetime.date
    current_gap_days: int  # days since last_checked (0 if checked today)
    longest_gap_days: int  # longest run of consecutive unchecked days, including the current one
    current_run_days: int  # consecutive days checked, ending today (0 if not checked today)
    longest_run_days: int  # longest run of consecutive days checked, ever


def _streak_result(name: str, checked_days: list[datetime.date], today: datetime.date) -> StreakResult:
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
    """Current/longest consecutive-day streaks (checked and unchecked) for each
    status activity that has at least one entry. Order matches category/activity
    sort order."""
    today = today or datetime.date.today()
    results = []
    for activity in _ordered_status_activities(session):
        checked_days = sorted(
            session.scalars(select(Entry.entry_date).where(Entry.activity_id == activity.id))
        )
        if checked_days:
            results.append(_streak_result(activity.name, checked_days, today))
    return results


@dataclass
class WeekdayCount:
    label: str
    count: int


@dataclass
class WeekdayFrequency:
    activity_name: str
    color: str | None
    total: int
    days: list[WeekdayCount]  # 7 entries, starting at week_start


def get_status_weekday_frequency(
    session: Session, week_start: int = 0
) -> list[WeekdayFrequency]:
    """How often each status activity has been checked on each day of the week,
    ordered starting at week_start (0=Monday..6=Sunday, matches Config.WEEK_START).
    Every status activity is included, even ones with zero entries so far."""
    results = []
    for activity in _ordered_status_activities(session):
        entry_days = session.scalars(
            select(Entry.entry_date).where(Entry.activity_id == activity.id)
        ).all()
        raw_counts = [0] * 7
        for d in entry_days:
            raw_counts[d.weekday()] += 1
        ordered_days = [
            WeekdayCount(
                label=calendar.day_abbr[(week_start + i) % 7],
                count=raw_counts[(week_start + i) % 7],
            )
            for i in range(7)
        ]
        results.append(
            WeekdayFrequency(
                activity_name=activity.name,
                color=activity.status_color,
                total=len(entry_days),
                days=ordered_days,
            )
        )
    return results


@dataclass
class StatusDayTotal:
    day: datetime.date
    previous_day_total: int


@dataclass
class StatusPreviousDayTotals:
    activity_name: str
    color: str | None
    entries: list[StatusDayTotal]


def get_status_previous_day_totals(session: Session) -> list[StatusPreviousDayTotals]:
    """For each status activity that has at least one checked day, every date
    it was checked alongside the total score (scored categories only) from the
    day before. Order matches category/activity sort order; entries within an
    activity are chronological."""
    results = []
    for activity in _ordered_status_activities(session):
        checked_days = sorted(
            session.scalars(select(Entry.entry_date).where(Entry.activity_id == activity.id))
        )
        if not checked_days:
            continue
        entries = [
            StatusDayTotal(
                day=day,
                previous_day_total=get_day_summary(session, day - datetime.timedelta(days=1)).total_score,
            )
            for day in checked_days
        ]
        results.append(
            StatusPreviousDayTotals(activity_name=activity.name, color=activity.status_color, entries=entries)
        )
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
