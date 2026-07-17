from __future__ import annotations

import datetime

from sqlalchemy import Date, DateTime, ForeignKey, UniqueConstraint, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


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
