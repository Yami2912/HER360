from datetime import datetime
from typing import Any

from app.services.dual_sync.sharing import publish_shared_event


def build_safe_ovulation_payload(predictor_output: dict[str, Any]) -> dict[str, Any]:
    """Extract only partner-safe fields from an ovulation predictor output dict."""
    status = predictor_output.get("status")
    if status != "success":
        return {}
    result = predictor_output.get("result") or {}
    ov_day = result.get("estimated_ovulation_day")
    half_width = result.get("interval_half_width_days")
    if ov_day is None:
        return {}
    confidence_band = "narrow" if isinstance(half_width, (int, float)) and half_width <= 2.5 else "standard"
    return {
        "window_status": "estimated_window_available",
        "confidence_band": confidence_band,
    }


def extract_loss_protocol_flags(protocol_snapshot: dict[str, Any] | None) -> tuple[bool, bool]:
    """Return (pregnancy_paused, loss_confirmed) from a loss_protocol.snapshot(...) dict."""
    if not protocol_snapshot:
        return False, False
    state = protocol_snapshot.get("workflow_state")
    loss_confirmed = state == "loss_confirmed"
    pregnancy_paused = state in ("loss_confirmed", "reactivation_pending")
    return pregnancy_paused, loss_confirmed


def publish_ovulation_contract_event(
    db,
    *,
    owner_user_id: str,
    source_ref: str,
    predictor_output: dict[str, Any],
    now: datetime | None = None,
):
    safe_payload = build_safe_ovulation_payload(predictor_output)
    if not safe_payload:
        raise PermissionError("ovulation_not_shareable_or_paused")
    return publish_shared_event(
        db,
        owner_user_id=owner_user_id,
        category="fertile_window_ovulation",
        source_ref=source_ref,
        payload=safe_payload,
        pregnancy_paused=False,
        loss_confirmed=False,
        now=now,
    )


def publish_pregnancy_update_with_protocol(
    db,
    *,
    owner_user_id: str,
    source_ref: str,
    payload: dict[str, Any],
    protocol_snapshot: dict[str, Any] | None,
    now: datetime | None = None,
):
    pregnancy_paused, loss_confirmed = extract_loss_protocol_flags(protocol_snapshot)
    return publish_shared_event(
        db,
        owner_user_id=owner_user_id,
        category="pregnancy_updates",
        source_ref=source_ref,
        payload=payload,
        pregnancy_paused=pregnancy_paused,
        loss_confirmed=loss_confirmed,
        now=now,
    )
