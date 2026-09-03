from __future__ import annotations

import calendar
import datetime
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from activity_tracker.models import Activity, Category, Entry, Insight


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


def _focus_scores_by_day(
    session: Session,
    activity_id: int | None,
    category_id: int | None,
    start: datetime.date,
    end: datetime.date,
) -> dict[datetime.date, int]:
    """Per-day score contributed by an insight's focus target (a single
    activity, or every activity in a category) over [start, end]. Status
    activities score 0, so a status focus yields an all-zero map."""
    query = (
        select(Entry.entry_date, func.sum(Activity.score))
        .join(Activity, Entry.activity_id == Activity.id)
        .where(Entry.entry_date >= start, Entry.entry_date <= end)
        .group_by(Entry.entry_date)
    )
    if activity_id is not None:
        query = query.where(Entry.activity_id == activity_id)
    else:
        query = query.where(Activity.category_id == category_id)
    return {entry_date: total for entry_date, total in session.execute(query).all()}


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
class InsightGridCell:
    # Number of the row's period's target-check days where the predictor was
    # checked on the offset day implied by the rule's direction (the literal
    # day before, or the literal day after). At day granularity this is
    # always 0 or 1; at week/month it can be higher (aggregated across each
    # such day).
    count: int
    # set only at day granularity, when count == 1: the single matched
    # offset date, for building a link. Aggregated week/month counts don't
    # correspond to one date, so this is None there. (For a score leg it's
    # the single offset date at day granularity regardless of value, still
    # for building a link.)
    matched_day: datetime.date | None
    label: str | None
    # Score legs (InsightRule.predictor_score): the cell shows `score` (the
    # activity score on the offset day, summed across the period's focus
    # days at week/month granularity) instead of `count`, and `count` stays
    # 0 so a score leg never keeps a week/month row on its own.
    is_score: bool = False
    score: int | None = None


@dataclass
class InsightGridRow:
    period_start: datetime.date
    label: str
    predictor_cells: list[InsightGridCell]  # aligned with InsightGrid.predictor_labels
    # Day granularity only (None at week/month): scores over the trailing 7
    # days ending the day before this row's date. `prev_week_total` is the
    # full roll-up (every scored category); `prev_week_focus` is only the
    # score contributed by this insight's focus target.
    prev_week_total: int | None = None
    prev_week_focus: int | None = None


@dataclass
class InsightGrid:
    name: str
    predictor_labels: list[str]
    rows: list[InsightGridRow]


def _checked_days_for(session: Session, activity_id: int | None, category_id: int | None) -> set[datetime.date]:
    """Days something was checked for a focus/predictor target — either a
    single activity, or (if activity_id is None) any activity in the given
    category."""
    if activity_id is not None:
        return set(session.scalars(select(Entry.entry_date).where(Entry.activity_id == activity_id)))
    return set(
        session.scalars(
            select(Entry.entry_date)
            .join(Activity, Entry.activity_id == Activity.id)
            .where(Activity.category_id == category_id)
        )
    )


def _all_entry_date_bounds(session: Session) -> tuple[datetime.date, datetime.date] | None:
    """(earliest entry_date across every activity, today), or None if there
    are no entries at all yet — the candidate day range for a negated
    focus's "days it wasn't checked" rows."""
    earliest = session.scalar(select(func.min(Entry.entry_date)))
    if earliest is None:
        return None
    return earliest, datetime.date.today()


def get_insight_grids(
    session: Session,
    insights: list[Insight],
    granularity: str = "day",
    week_start: int = 0,
) -> list[InsightGrid]:
    """One grid per `Insight` (in `insights` order — pass them pre-sorted by
    `sort_order`), one row per period, one column per leg (`InsightRule`)
    attached to that insight. `grid.name` is the insight's own user-chosen
    name, not derived from any activity/category. Rows are the insight's
    focus's checked days — the focus is either a single activity
    (`focus_activity_id`) or a whole category (`focus_category_id`, meaning
    "any activity in this category checked that day", via
    `_checked_days_for`); if `focus_negate` is set, rows are instead every
    day the focus was *not* checked, across the full range returned by
    `_all_entry_date_bounds` (the earliest entry ever recorded to today) —
    e.g. a focus of the "Out of the House" category with `focus_negate=True`
    surfaces "days I didn't leave the house". A leg's predictor is likewise
    either a single activity or a whole category. A leg's column label is
    "{predictor name} (day before)", "(day after)", or "(same day)"
    depending on its `direction`, so the same predictor can appear twice
    under one insight with different directions — and "(not day before)"/
    "(not day after)"/"(not same day)" for legacy legs with `negate` set
    (no longer settable from the UI — predictors don't need a negative
    option — but still honored for rows created before that was removed),
    in which case a day matches when the
    predictor was *not* checked on the offset day instead of when it was
    (e.g. "headache days without a preceding Took Edible"). A cell counts how
    many of the row's period's focus-check days had that leg's predictor
    checked (or, if `negate`, NOT checked) on the offset day implied by its
    direction ("before" -> day - 1, "after" -> day + 1, "same" -> day + 0) — at day granularity
    this degrades to 0 or 1 (matching the single day), at week/month it
    aggregates across every matching day in the period, rather than
    comparing to the *previous*/*next* period as a whole (which doesn't tell
    you which days of the week/month actually matched). At day granularity,
    every day the focus activity was checked gets a row, correlated or not
    (a mismatch is still useful there — see the "—" cells). At week/month
    granularity, a period only gets a row if it contains *some* correlation
    (at least one leg's count > 0 for that period) — periods where the focus
    activity fired with nothing correlating on any leg are dropped rather
    than padded out with all-zero rows; a period that does get a row can
    still show 0 in some of its columns, just not all of them. Every
    `Insight` passed in produces a grid (even with empty legs/rows) — the
    caller decides which insights to show."""
    grids = []
    for insight in insights:
        focus_checked_days = _checked_days_for(
            session, insight.focus_activity_id, insight.focus_category_id
        )
        if insight.focus_negate:
            bounds = _all_entry_date_bounds(session)
            if bounds is None:
                checked_days = []
            else:
                start, end = bounds
                num_days = (end - start).days + 1
                all_days = {start + datetime.timedelta(days=i) for i in range(num_days)}
                checked_days = sorted(all_days - focus_checked_days)
        else:
            checked_days = sorted(focus_checked_days)

        predictor_labels = []
        offsets = []
        negates = []
        predictor_day_sets = []
        rule_is_score = []
        score_cat_ids = []  # per score leg: None => app-wide total, else a category id
        for rule in sorted(insight.rules, key=lambda r: r.sort_order):
            offset = {"before": -1, "after": 1, "same": 0}[rule.direction]
            suffix = {"before": "day before", "after": "day after", "same": "same day"}[rule.direction]
            if rule.predictor_score:
                if rule.predictor_category_id is not None:
                    cat = session.get(Category, rule.predictor_category_id)
                    name = f"{cat.name} score" if cat else "? score"
                else:
                    name = "Total activity score"
                predictor_labels.append(f"{name} ({suffix})")
                offsets.append(offset)
                negates.append(False)
                predictor_day_sets.append(None)
                rule_is_score.append(True)
                score_cat_ids.append(rule.predictor_category_id)
                continue
            if rule.predictor_activity_id is not None:
                predictor = session.get(Activity, rule.predictor_activity_id)
            else:
                predictor = session.get(Category, rule.predictor_category_id)
            days = _checked_days_for(session, rule.predictor_activity_id, rule.predictor_category_id)
            if rule.negate:
                suffix = f"not {suffix}"
            predictor_labels.append(f"{predictor.name} ({suffix})" if predictor else f"? ({suffix})")
            offsets.append(offset)
            negates.append(rule.negate)
            predictor_day_sets.append(days)
            rule_is_score.append(False)
            score_cat_ids.append(None)

        # Per-day, per-category score data for score legs — computed once
        # over the widest window any offset day can reach (focus days ±1).
        score_by_day_cat: dict[datetime.date, dict[int, int]] = {}
        scored_category_ids: set[int] = set()
        if any(rule_is_score) and checked_days:
            scored_category_ids = {c.id for c in _ordered_categories(session)}
            score_by_day_cat = _scores_by_day_and_category(
                session,
                min(checked_days) - datetime.timedelta(days=1),
                max(checked_days) + datetime.timedelta(days=1),
            )

        def _score_on(day: datetime.date, category_id: int | None) -> int:
            day_map = score_by_day_cat.get(day, {})
            if category_id is None:
                return sum(v for k, v in day_map.items() if k in scored_category_ids)
            return day_map.get(category_id, 0)

        # Trailing-week score columns are day-granularity only. Precompute
        # per-day totals across the widest window any row can reach back into
        # (7 days before the earliest focus day, through the day before the
        # latest), then slice per row.
        prev_total_by_day: dict[datetime.date, int] = {}
        prev_focus_by_day: dict[datetime.date, int] = {}
        if granularity == "day" and checked_days:
            span_start = min(checked_days) - datetime.timedelta(days=7)
            span_end = max(checked_days) - datetime.timedelta(days=1)
            if span_start <= span_end:
                prev_total_by_day = {
                    s.day: s.total_score
                    for s in get_range_summaries(session, span_start, span_end)
                }
                prev_focus_by_day = _focus_scores_by_day(
                    session,
                    insight.focus_activity_id,
                    insight.focus_category_id,
                    span_start,
                    span_end,
                )

        rows = []
        for period_start in _period_starts_for_days(checked_days, granularity, week_start):
            range_start, range_end = _period_bounds(period_start, granularity, week_start)
            days_in_period = [d for d in checked_days if range_start <= d <= range_end]

            cells = []
            for offset, negate, days, is_score, score_cat_id in zip(
                offsets, negates, predictor_day_sets, rule_is_score, score_cat_ids
            ):
                if is_score:
                    offset_days = [d + datetime.timedelta(days=offset) for d in days_in_period]
                    single_day = offset_days[0] if granularity == "day" and offset_days else None
                    cells.append(
                        InsightGridCell(
                            count=0,
                            matched_day=single_day,
                            label=None,
                            is_score=True,
                            score=sum(_score_on(od, score_cat_id) for od in offset_days),
                        )
                    )
                    continue
                matched_offset_days = [
                    d + datetime.timedelta(days=offset)
                    for d in days_in_period
                    if ((d + datetime.timedelta(days=offset)) in days) != negate
                ]
                single_day = matched_offset_days[0] if granularity == "day" and matched_offset_days else None
                cells.append(
                    InsightGridCell(
                        count=len(matched_offset_days),
                        matched_day=single_day,
                        label=_period_label(single_day, "day", week_start) if single_day else None,
                    )
                )

            if granularity != "day" and not any(c.count > 0 for c in cells):
                continue

            prev_week_total = prev_week_focus = None
            if granularity == "day":
                window = [
                    period_start - datetime.timedelta(days=n) for n in range(1, 8)
                ]
                prev_week_total = sum(prev_total_by_day.get(d, 0) for d in window)
                prev_week_focus = sum(prev_focus_by_day.get(d, 0) for d in window)

            rows.append(
                InsightGridRow(
                    period_start=period_start,
                    label=_period_label(period_start, granularity, week_start),
                    predictor_cells=cells,
                    prev_week_total=prev_week_total,
                    prev_week_focus=prev_week_focus,
                )
            )
        grids.append(
            InsightGrid(
                name=insight.name,
                predictor_labels=predictor_labels,
                rows=rows,
            )
        )
    return grids


@dataclass
class WindowInsightDayCell:
    date: datetime.date
    score: int  # total activity score that day (all scored categories, or one)


@dataclass
class WindowInsightRow:
    symptom_day: datetime.date
    day_cells: list[WindowInsightDayCell]  # ordered oldest -> newest, len == window_days
    total: int


@dataclass
class WindowInsightBlock:
    label: str  # "All activity" or a category name
    category_id: int | None  # None for the all-activity block
    rows: list[WindowInsightRow]


@dataclass
class WindowInsightGrid:
    name: str
    window_days: int | None
    day_offsets: list[int]  # e.g. [-5, -4, -3, -2, -1], for column headers
    blocks: list[WindowInsightBlock]
    has_symptoms: bool


def get_window_insight_grids(
    session: Session,
    insights: list[Insight],
    today: datetime.date | None = None,
) -> list[WindowInsightGrid]:
    """One grid per "activity window" `Insight` (one whose `window_days` is
    set), in the given order. A row is a day one of the insight's
    `symptom_activities` was checked; the columns are the `window_days` days
    *strictly before* that day, each showing the total activity score on
    that day, followed by the window total. If the insight has
    `window_categories`, the whole table is repeated as one stacked block
    per category (restricted to that category's activities); otherwise a
    single "All activity" block sums every scored category. Every insight
    passed in produces a grid, even with no symptoms or no symptom days
    yet — the caller decides which to show."""
    today = today or datetime.date.today()
    scored_ids = {c.id for c in _ordered_categories(session)}

    grids = []
    for insight in insights:
        n = insight.window_days
        symptom_ids = [a.id for a in insight.symptom_activities]
        symptom_days = (
            sorted(
                set(
                    session.scalars(
                        select(Entry.entry_date).where(Entry.activity_id.in_(symptom_ids))
                    )
                )
            )
            if symptom_ids
            else []
        )
        offsets = list(range(-n, 0)) if n else []

        if symptom_days and n:
            range_start = symptom_days[0] - datetime.timedelta(days=n)
            range_end = symptom_days[-1] - datetime.timedelta(days=1)
            scores_by_day = _scores_by_day_and_category(session, range_start, range_end)
        else:
            scores_by_day = {}

        block_specs: list[tuple[str, int | None]] = (
            [(c.name, c.id) for c in insight.window_categories if c.id in scored_ids]
            if insight.window_categories
            else [("All activity", None)]
        )

        blocks = []
        for label, category_id in block_specs:
            rows = []
            for day in symptom_days:
                cells = []
                for offset in offsets:
                    cell_date = day + datetime.timedelta(days=offset)
                    day_map = scores_by_day.get(cell_date, {})
                    if category_id is None:
                        score = sum(v for k, v in day_map.items() if k in scored_ids)
                    else:
                        score = day_map.get(category_id, 0)
                    cells.append(WindowInsightDayCell(date=cell_date, score=score))
                rows.append(
                    WindowInsightRow(
                        symptom_day=day,
                        day_cells=cells,
                        total=sum(c.score for c in cells),
                    )
                )
            blocks.append(WindowInsightBlock(label=label, category_id=category_id, rows=rows))

        grids.append(
            WindowInsightGrid(
                name=insight.name,
                window_days=n,
                day_offsets=offsets,
                blocks=blocks,
                has_symptoms=bool(symptom_ids),
            )
        )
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
