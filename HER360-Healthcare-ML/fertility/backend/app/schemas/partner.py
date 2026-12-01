from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field


class InvitationCreate(BaseModel):
    invitee_user_id: str = Field(min_length=1, max_length=128)
    expires_in_hours: int | None = Field(default=None, ge=1, le=720)


class InvitationCreatedResponse(BaseModel):
    invitation_id: int
    invite_token: str
    inviter_user_id: str
    invitee_user_id: str
    status: str
    expires_at: datetime


class InvitationRespondRequest(BaseModel):
    decision: Literal["accept", "decline"]
    invite_token: str | None = None


class ConnectionResponse(BaseModel):
    connection_id: int | None = None
    primary_user_id: str | None = None
    partner_user_id: str | None = None
    status: str
    created_at: datetime | None = None
    disconnected_at: datetime | None = None
