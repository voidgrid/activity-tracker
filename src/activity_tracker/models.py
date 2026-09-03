from __future__ import annotations

import datetime

from sqlalchemy import Column, Date, DateTime, ForeignKey, Integer, Table, UniqueConstraint, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


# Association tables for "activity window" insights (see Insight.window_days):
# which status activities count as this insight's symptoms, and which scored
# categories get their own stacked block (empty -> a single "all activity" block).
insight_symptoms = Table(
    "insight_symptoms",
    Base.metadata,
    Column("insight_id", Integer, ForeignKey("insights.id"), primary_key=True),
    Column("activity_id", Integer, ForeignKey("activities.id"), primary_key=True),
)

insight_window_categories = Table(
    "insight_window_categories",
    Base.metadata,
    Column("insight_id", Integer, ForeignKey("insights.id"), primary_key=True),
    Column("category_id", Integer, ForeignKey("categories.id"), primary_key=True),
)


class Category(Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(unique=True)
    sort_order: Mapped[int] = mapped_column(default=0)
    is_status: Mapped[bool] = mapped_column(default=False)

    activities: Mapped[list["Activity"]] = relationship(back_populates="category")


class Activity(Base):
    __tablename__ = "activities"

    id: Mapped[int] = mapped_column(primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"))
    name: Mapped[str]
    score: Mapped[int]
    sort_order: Mapped[int] = mapped_column(default=0)
    is_active: Mapped[bool] = mapped_column(default=True)
    status_color: Mapped[str | None] = mapped_column(default=None)

    category: Mapped[Category] = relationship(back_populates="activities")
    entries: Mapped[list["Entry"]] = relationship(back_populates="activity")


class Entry(Base):
    __tablename__ = "entries"
    __table_args__ = (
        UniqueConstraint("activity_id", "entry_date", name="uq_entry_activity_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    activity_id: Mapped[int] = mapped_column(ForeignKey("activities.id"))
    entry_date: Mapped[datetime.date] = mapped_column(Date)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    activity: Mapped[Activity] = relationship(back_populates="entries")


class Insight(Base):
    __tablename__ = "insights"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(unique=True)
    # Exactly one of focus_activity_id/focus_category_id is set (enforced in
    # app.py, not a DB constraint). A category focus means "any activity in
    # this category checked that day".
    focus_activity_id: Mapped[int | None] = mapped_column(ForeignKey("activities.id"), default=None)
    focus_category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id"), default=None)
    # When True, rows are days the focus was NOT checked (over every day
    # from the first entry ever recorded to today), instead of days it was.
    focus_negate: Mapped[bool] = mapped_column(default=False)
    sort_order: Mapped[int] = mapped_column(default=0)
    # When set (>= 1), this is an "activity window" insight instead of a
    # leg-based one: focus_*/rules are unused; instead symptom_activities +
    # window_categories drive it, and it shows, for every day one of its
    # symptoms was checked, the total activity score on each of the
    # window_days days strictly before it (plus a window total). NULL = a
    # normal leg-based insight, behaviour unchanged.
    window_days: Mapped[int | None] = mapped_column(default=None)

    focus_activity: Mapped[Activity | None] = relationship(foreign_keys=[focus_activity_id])
    focus_category: Mapped[Category | None] = relationship(foreign_keys=[focus_category_id])
    rules: Mapped[list["InsightRule"]] = relationship(
        back_populates="insight", cascade="all, delete-orphan", order_by="InsightRule.sort_order"
    )
    symptom_activities: Mapped[list[Activity]] = relationship(
        secondary=insight_symptoms, order_by="Activity.sort_order"
    )
    window_categories: Mapped[list[Category]] = relationship(
        secondary=insight_window_categories, order_by="Category.sort_order"
    )

    @property
    def is_window(self) -> bool:
        return self.window_days is not None


class InsightRule(Base):
    __tablename__ = "insight_rules"
    __table_args__ = (
        UniqueConstraint(
            "insight_id", "predictor_activity_id", "direction", "negate",
            name="uq_insight_rule_leg",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    insight_id: Mapped[int] = mapped_column(ForeignKey("insights.id"))
    # Kept in sync with insight.focus_activity_id at creation time (None if
    # the focus is a category). Predates Insight (see migration history) —
    # not user-chosen per rule anymore, but left in place since this repo
    # never drops columns holding already-configured data.
    target_activity_id: Mapped[int | None] = mapped_column(ForeignKey("activities.id"), default=None)
    # For a checked/not-checked leg, exactly one of
    # predictor_activity_id/predictor_category_id is set (enforced in
    # app.py); a category predictor means "any activity in this category
    # checked on the offset day". For a score leg (predictor_score=True)
    # predictor_activity_id is always NULL, and predictor_category_id is
    # NULL for the app-wide total across every scored category or a scored
    # category id for just that category's score.
    predictor_activity_id: Mapped[int | None] = mapped_column(ForeignKey("activities.id"), default=None)
    predictor_category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id"), default=None)
    # When True this leg is a *score* predictor, not a checked/not-checked
    # one: its grid cell shows the activity score on the offset day instead
    # of a match count, and it never counts as a "correlation" for
    # week/month row filtering. `direction` still selects the offset day.
    predictor_score: Mapped[bool] = mapped_column(default=False)
    direction: Mapped[str]  # "before", "after", or "same" — predictor checked the day before/after/of the target
    # Legacy: when True, a day matches when the predictor was NOT checked on
    # the offset day, instead of when it was. No longer settable from the UI
    # (predictors don't need a negative option) — kept for rows created
    # before that was removed, since this repo never drops columns holding
    # already-configured data.
    negate: Mapped[bool] = mapped_column(default=False)
    sort_order: Mapped[int] = mapped_column(default=0)

    insight: Mapped[Insight] = relationship(back_populates="rules")
    target_activity: Mapped[Activity | None] = relationship(foreign_keys=[target_activity_id])
    predictor_activity: Mapped[Activity | None] = relationship(foreign_keys=[predictor_activity_id])
    predictor_category: Mapped[Category | None] = relationship(foreign_keys=[predictor_category_id])
