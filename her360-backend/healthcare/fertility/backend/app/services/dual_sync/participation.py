import json
from datetime import datetime, timezone
from app.models.partner import DUAL_SYNC_CATEGORIES, PartnerConnection
from app.models.permission import PartnerPermission
from app.models.shared_activity import NotificationJob, SharedEvent, SharedTask
from app.services.dual_sync.permissions import is_category_permitted
from app.services.dual_sync.sharing import SAFE_FIELD_ALLOWLIST

# Explicit documentation of what is excluded from each category for transparency
EXCLUDED_FIELDS: dict[str, list[str]] = {
    "cycle_updates": ["private_notes", "symptoms", "bleeding_details"],
    "fertile_window_ovulation": ["raw_cycle_dates", "prediction_errors", "pause_reason"],
    "pregnancy_updates": ["medical_notes", "loss_details"],
    "reminders": ["private_body_text"],
    "shared_tasks_activities": ["private_health_logs"],
    "pregnancy_loss_information": ["automatic_loss_disclosure", "clinical_notes"],
    "ppd_information": ["epds_answers", "epds_total_score", "item_10_flag"],
}


def get_partner_dashboard(db, *, partner_user_id: str, now: datetime | None = None) -> dict:
    """Read-only Partner Participation Dashboard. Exposes ONLY currently permitted items."""
    ts = now or datetime.now(timezone.utc)
    conn = (
        db.query(PartnerConnection)
        .filter(PartnerConnection.partner_user_id == partner_user_id)
        .order_by(PartnerConnection.id.desc())
        .first()
    )
    if conn is None or conn.status not in ("active", "accepted_pending_permissions"):
        raise PermissionError("not_active_partner")

    events = (
        db.query(SharedEvent)
        .filter(SharedEvent.connection_id == conn.id)
        .order_by(SharedEvent.id.desc())
        .all()
    )
    safe_events = [
        {
            "id": e.id,
            "category": e.category,
            "source_ref": e.source_ref,
            "safe_payload": json.loads(e.safe_payload_json),
            "created_at": e.created_at,
        }
        for e in events
        if is_category_permitted(db, conn, e.category, now=ts)
    ]

    tasks_allowed = is_category_permitted(db, conn, "shared_tasks_activities", now=ts)
    tasks = []
    if tasks_allowed:
        rows = (
            db.query(SharedTask)
            .filter(SharedTask.connection_id == conn.id)
            .order_by(SharedTask.id.desc())
            .all()
        )
        tasks = [
            {
                "id": t.id,
                "title": t.title,
                "due_at": t.due_at,
                "status": t.status,
                "acknowledged_at": t.acknowledged_at,
            }
            for t in rows
        ]

    return {
        "connection_id": conn.id,
        "connection_status": conn.status,
        "shared_events": safe_events,
        "shared_tasks": tasks,
        "notice": "Only information explicitly authorized by the primary user is shown.",
    }


def get_permission_transparency(db, *, primary_user_id: str) -> dict:
    """Permission Transparency Centre for the primary user."""
    conn = (
        db.query(PartnerConnection)
        .filter(PartnerConnection.primary_user_id == primary_user_id)
        .order_by(PartnerConnection.id.desc())
        .first()
    )
    if conn is None:
        raise LookupError("connection_not_found")

    perms = (
        db.query(PartnerPermission)
        .filter(PartnerPermission.connection_id == conn.id)
        .all()
    )
    perm_map = {p.category: p for p in perms}

    queued_jobs = (
        db.query(NotificationJob)
        .filter(NotificationJob.connection_id == conn.id, NotificationJob.status == "queued")
        .all()
    )
    queued_by_cat: dict[str, int] = {}
    for j in queued_jobs:
        queued_by_cat[j.category] = queued_by_cat.get(j.category, 0) + 1

    categories = []
    for cat in DUAL_SYNC_CATEGORIES:
        p = perm_map.get(cat)
        categories.append({
            "category": cat,
            "state": p.state if p else "not_granted",
            "granted_at": p.granted_at if p else None,
            "revoked_at": p.revoked_at if p else None,
            "expires_at": p.expires_at if p else None,
            "included_fields": sorted(SAFE_FIELD_ALLOWLIST.get(cat, set())),
            "excluded_fields": EXCLUDED_FIELDS.get(cat, []),
            "queued_notifications": queued_by_cat.get(cat, 0),
        })

    return {
        "connection_id": conn.id,
        "connection_status": conn.status,
        "categories": categories,
    }
