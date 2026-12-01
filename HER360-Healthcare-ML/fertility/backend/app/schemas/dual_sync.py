from datetime import datetime
from typing import Any
from pydantic import BaseModel, Field


class SharedEventPublishRequest(BaseModel):
    category: str
    source_ref: str = Field(min_length=1, max_length=128)
    payload: dict[str, Any]
    pregnancy_paused: bool = False
    loss_confirmed: bool = False


class SharedEventOut(BaseModel):
    id: int
    category: str
    source_ref: str
    safe_payload: dict[str, Any]
    created_at: datetime


class SharedTaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    due_at: datetime | None = None


class SharedTaskOut(BaseModel):
    id: int
    title: str
    due_at: datetime | None = None
    status: str
    acknowledged_at: datetime | None = None
    acknowledged_by: str | None = None


class NotificationEnqueueRequest(BaseModel):
    recipient_user_id: str
    category: str
    message_id: str = Field(min_length=1, max_length=128)
    scheduled_for: datetime | None = None


class NotificationJobOut(BaseModel):
    id: int
    recipient_user_id: str
    category: str
    message_id: str
    status: str
    scheduled_for: datetime
    processed_at: datetime | None = None
