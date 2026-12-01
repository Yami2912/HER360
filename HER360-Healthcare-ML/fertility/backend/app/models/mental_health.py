from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, Float, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class MentalHealthCheckIn(Base):
    __tablename__ = "mh_checkins"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    checkin_date: Mapped[str] = mapped_column(String(32), index=False, nullable=False)
    mood_rating_0_10: Mapped[float] = mapped_column(Float, nullable=False)
    stress_rating_0_10: Mapped[float] = mapped_column(Float, nullable=False)
    sleep_duration_hours: Mapped[float] = mapped_column(Float, nullable=False)
    primary_emotion: Mapped[str | None] = mapped_column(String(64), nullable=True)
    concern_category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    support_priority: Mapped[str] = mapped_column(String(32), nullable=False)
    note_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    private_by_default: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class MentalHealthPlanRecord(Base):
    __tablename__ = "mh_support_plans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    mode: Mapped[str] = mapped_column(String(32), nullable=False)
    detected_emotion: Mapped[str | None] = mapped_column(String(64), nullable=True)
    detected_concern: Mapped[str | None] = mapped_column(String(64), nullable=True)
    support_priority: Mapped[str] = mapped_column(String(32), nullable=False)
    plan_payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class MentalHealthFeedback(Base):
    __tablename__ = "mh_intervention_feedback"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    intervention_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    completion_status: Mapped[str] = mapped_column(String(32), nullable=False)
    helpfulness_rating_1_5: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(String(128), nullable=True)
    continued_support_required: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
