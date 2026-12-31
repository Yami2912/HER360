"""
HER360 Safety: request and response shapes (Pydantic v2).

Every route returns the shared HER360 envelope (same fields as Healthcare):
user_id, feature, status, data_quality, result, warnings[{code, message}], generated_at, version.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

Status = Literal["success", "insufficient_data", "error", "paused"]
Quality = Literal["sufficient", "limited", "insufficient", "not_applicable"]
WalkState = Literal["active", "countdown", "alerted", "overdue_checkin", "ended"]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Warning_(BaseModel):
    code: str
    message: str


class Envelope(BaseModel):
    user_id: Optional[str] = None
    feature: str
    status: Status
    data_quality: Quality
    result: Dict[str, Any] = Field(default_factory=dict)
    warnings: List[Warning_] = Field(default_factory=list)
    generated_at: str = Field(default_factory=now_iso)
    version: str = "v1"


def envelope(feature: str, status: Status, quality: Quality, result: Optional[Dict[str, Any]] = None,
             warnings: Optional[List[Warning_]] = None, user_id: Optional[str] = None) -> Dict[str, Any]:
    return Envelope(user_id=user_id, feature=feature, status=status, data_quality=quality,
                    result=result or {}, warnings=warnings or []).model_dump(mode="json")


class Contact(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    phone: Optional[str] = Field(default=None, max_length=20)        # for the SMS fallback
    push_token: Optional[str] = Field(default=None, max_length=300)  # for Firebase push, if they use the app


class GeoFix(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    accuracy_m: Optional[float] = Field(default=None, ge=0, le=100_000)
    at: Optional[str] = None                                          # ISO time from the phone; server time if empty


PIN = r"^[0-9]{4,6}$"


class WalkStartRequest(BaseModel):
    user_id: str = Field(min_length=1)
    display_name: str = Field(default="Your contact", min_length=1, max_length=40)   # shown to her contacts
    destination_label: str = Field(min_length=1, max_length=120)      # "Home", "Hostel", never a full address here
    eta_minutes: int = Field(ge=1, le=600)
    contacts: List[Contact] = Field(default_factory=list, max_length=5)   # empty = use her saved contacts
    start_fix: Optional[GeoFix] = None
    destination_fix: Optional[GeoFix] = None                          # enables the off-route check
    listen_audio: bool = True                                         # she can walk with only the ETA check
    safety_pin: Optional[str] = Field(default=None, pattern=PIN)      # asked when cancelling / arriving
    duress_pin: Optional[str] = Field(default=None, pattern=PIN)      # looks like a cancel, silently alerts
    checkin_every_min: Optional[int] = Field(default=None, ge=2, le=60)   # silent vibration check-ins


class AutoModeRequest(BaseModel):
    """One-time setup of automatic Walk With Me."""
    display_name: str = Field(default="Your contact", min_length=1, max_length=40)
    safe_places: List[GeoFix] = Field(default_factory=list, max_length=10)     # home, hostel, college: no listening there
    safety_pin: Optional[str] = Field(default=None, pattern=PIN)      # asked before automatic mode can be turned off
    duress_pin: Optional[str] = Field(default=None, pattern=PIN)
    checkin_every_min: Optional[int] = Field(default=None, ge=2, le=60)


class PinRequest(BaseModel):
    pin: Optional[str] = Field(default=None, pattern=PIN)


class ContactsRequest(BaseModel):
    contacts: List[Contact] = Field(min_length=1, max_length=5)


class SosRequest(BaseModel):
    user_id: str = Field(min_length=1)
    display_name: str = Field(default="Your contact", min_length=1, max_length=40)
    contacts: List[Contact] = Field(default_factory=list, max_length=5)   # empty = use her saved contacts
    fix: Optional[GeoFix] = None

ImageAbuseSituation = Literal["blackmail_threat", "leaked_online", "morphed_deepfake"]
ImageAbusePlatform = Literal["instagram", "facebook", "whatsapp", "x", "youtube", "telegram", "google_search", "other"]


class ImageAbuseTriageRequest(BaseModel):
    age: Optional[int] = Field(default=None, ge=10, le=100)
    situation: ImageAbuseSituation
    platform: ImageAbusePlatform = "other"
    has_original_copy: bool = True


class TakedownNoticeRequest(BaseModel):
    age: Optional[int] = Field(default=None, ge=10, le=100)
    situation: ImageAbuseSituation
    platform: ImageAbusePlatform = "other"
    offending_url_or_handle: str = Field(min_length=2, max_length=300)
    incident_date: Optional[str] = Field(default=None, max_length=60)
    complainant_label: str = Field(default="Affected Individual", min_length=1, max_length=80)


class SpeechRequest(BaseModel):
    text: str = Field(min_length=1, max_length=500)     # what the phone's speech recogniser heard (not stored)
