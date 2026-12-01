from datetime import datetime
from pydantic import BaseModel


class PermissionGrantRequest(BaseModel):
    expires_at: datetime | None = None


class CategoryPermissionItem(BaseModel):
    category: str
    state: str
    granted_at: datetime | None = None
    revoked_at: datetime | None = None
    expires_at: datetime | None = None


class PermissionListResponse(BaseModel):
    connection_id: int
    permissions: list[CategoryPermissionItem]
    notice: str | None = None
