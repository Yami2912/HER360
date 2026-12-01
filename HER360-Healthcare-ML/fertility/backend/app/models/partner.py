from datetime import datetime, timezone
from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base

DUAL_SYNC_CATEGORIES = (
    "cycle_updates",
    "fertile_window_ovulation",
    "pregnancy_updates",
    "reminders",
    "shared_tasks_activities",
    "pregnancy_loss_information",
    "ppd_information",
)

CONNECTION_STATES = (
    "not_connected",
    "invitation_pending",
    "declined",
    "expired",
    "accepted_pending_permissions",
    "active",
    "disconnected",
)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PartnerInvitation(Base):
    __tablename__ = "partner_invitations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    inviter_user_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    invitee_user_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(40), default="invitation_pending", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PartnerConnection(Base):
    __tablename__ = "partner_connections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    primary_user_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    partner_user_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(40), default="accepted_pending_permissions", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
    disconnected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    disconnected_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
