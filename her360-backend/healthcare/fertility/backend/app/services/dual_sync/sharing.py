import json
from datetime import datetime, timezone

from app.models.shared_activity import NotificationJob, SharedEvent, SharedTask
from app.services.dual_sync.audit import record_audit
from app.services.dual_sync.connections import get_connection_for_user
from app.services.dual_sync.permissions import is_category_permitted

SAFE_FIELD_ALLOWLIST: dict[str, set[str]] = {
    "cycle_updates": {"cycle_day", "cycle_phase"},
    "fertile_window_ovulation": {"window_status", "confidence_band"},
    "pregnancy_updates": {"milestone_label", "week_number"},
    "reminders": {"reminder_type", "scheduled_date"},
    "shared_tasks_activities": {"activity_label", "scheduled_date"},
    "pregnancy_loss_information": {"loss_support_shared"},
    "ppd_information": {"partner_check_in_opt_in"},
}


def _now(now: datetime | None = None) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    return now if now.tzinfo else now.replace(tzinfo=timezone.utc)


def _filter_payload(category: str, raw_payload: dict) -> dict:
    allowed = SAFE_FIELD_ALLOWLIST.get(category, set())
    return {k: v for k, v in raw_payload.items() if k in allowed}


def publish_shared_event(
    db,
    *,
    owner_user_id: str,
    category: str,
    source_ref: str,
    payload: dict,
    pregnancy_paused: bool = False,
    loss_confirmed: bool = False,
    now: datetime | None = None,
) -> SharedEvent:
    ts = _now(now)
    conn = get_connection_for_user(db, owner_user_id)
    if conn is None or conn.primary_user_id != owner_user_id or conn.status == "disconnected":
        record_audit(db, actor_user_id=owner_user_id, action="publish_event", outcome="denied", detail_code="no_active_primary_connection")
        raise PermissionError("no_active_primary_connection")
    if category == "pregnancy_updates" and (pregnancy_paused or loss_confirmed):
        record_audit(db, actor_user_id=owner_user_id, connection_id=conn.id, action="publish_event", outcome="suppressed", detail_code="pregnancy_paused_by_protocol")
        raise PermissionError("pregnancy_paused_by_protocol")
    if not is_category_permitted(db, conn, category, now=ts):
        record_audit(db, actor_user_id=owner_user_id, connection_id=conn.id, action="publish_event", outcome="denied", detail_code=f"permission_not_granted:{category}")
        raise PermissionError(f"permission_not_granted:{category}")

    safe_payload = _filter_payload(category, payload)
    ev = SharedEvent(
        connection_id=conn.id,
        owner_user_id=owner_user_id,
        category=category,
        source_ref=source_ref,
        safe_payload_json=json.dumps(safe_payload, sort_keys=True),
        created_at=ts,
    )
    db.add(ev)
    db.flush()
    record_audit(db, actor_user_id=owner_user_id, connection_id=conn.id, action="publish_event", outcome="allowed", detail_code=f"published:{category}")
    return ev


def list_partner_events(db, *, partner_user_id: str, category: str | None = None, now: datetime | None = None) -> list[SharedEvent]:
    ts = _now(now)
    conn = get_connection_for_user(db, partner_user_id)
    if conn is None or conn.partner_user_id != partner_user_id or conn.status == "disconnected":
        record_audit(db, actor_user_id=partner_user_id, action="read_events", outcome="denied", detail_code="not_active_partner")
        raise PermissionError("not_active_partner")

    query = db.query(SharedEvent).filter(SharedEvent.connection_id == conn.id)
    if category is not None:
        query = query.filter(SharedEvent.category == category)
    rows = query.order_by(SharedEvent.id.asc()).all()

    permitted_rows: list[SharedEvent] = []
    for row in rows:
        if is_category_permitted(db, conn, row.category, now=ts):
            permitted_rows.append(row)
        else:
            record_audit(db, actor_user_id=partner_user_id, connection_id=conn.id, action="read_events", outcome="denied", detail_code=f"category_not_permitted:{row.category}")
    return permitted_rows


def create_shared_task(
    db,
    *,
    owner_user_id: str,
    title: str,
    due_at: datetime | None = None,
    now: datetime | None = None,
) -> SharedTask:
    ts = _now(now)
    conn = get_connection_for_user(db, owner_user_id)
    if conn is None or conn.primary_user_id != owner_user_id or conn.status == "disconnected":
        raise PermissionError("no_active_primary_connection")
    if not is_category_permitted(db, conn, "shared_tasks_activities", now=ts):
        raise PermissionError("permission_not_granted:shared_tasks_activities")

    task = SharedTask(
        connection_id=conn.id,
        owner_user_id=owner_user_id,
        partner_user_id=conn.partner_user_id,
        title=title,
        due_at=due_at,
        status="pending",
        created_at=ts,
    )
    db.add(task)
    db.flush()
    record_audit(db, actor_user_id=owner_user_id, connection_id=conn.id, action="create_task", outcome="allowed", detail_code="task_created")
    return task


def acknowledge_shared_task(db, *, task_id: int, partner_user_id: str, now: datetime | None = None) -> SharedTask:
    ts = _now(now)
    task = db.query(SharedTask).filter(SharedTask.id == task_id).first()
    if task is None:
        raise LookupError("task_not_found")
    conn = db.query(PartnerConnection := __import__("app.models.partner", fromlist=["PartnerConnection"]).PartnerConnection).filter(PartnerConnection.id == task.connection_id).first()
    if conn is None or conn.partner_user_id != partner_user_id or conn.status == "disconnected":
        record_audit(db, actor_user_id=partner_user_id, connection_id=task.connection_id, action="acknowledge_task", outcome="denied", detail_code="not_active_partner")
        raise PermissionError("not_active_partner")
    if not is_category_permitted(db, conn, "shared_tasks_activities", now=ts):
        record_audit(db, actor_user_id=partner_user_id, connection_id=conn.id, action="acknowledge_task", outcome="denied", detail_code="permission_not_granted:shared_tasks_activities")
        raise PermissionError("permission_not_granted:shared_tasks_activities")

    task.status = "acknowledged"
    task.acknowledged_at = ts
    task.acknowledged_by = partner_user_id
    record_audit(db, actor_user_id=partner_user_id, connection_id=conn.id, action="acknowledge_task", outcome="allowed", detail_code="task_acknowledged_activity_only")
    return task


def enqueue_notification(
    db,
    *,
    actor_user_id: str,
    recipient_user_id: str,
    category: str,
    message_id: str,
    scheduled_for: datetime | None = None,
    now: datetime | None = None,
) -> NotificationJob:
    ts = _now(now)
    conn = get_connection_for_user(db, actor_user_id)
    if conn is None or conn.primary_user_id != actor_user_id:
        raise PermissionError("no_active_primary_connection")
    job = NotificationJob(
        connection_id=conn.id,
        recipient_user_id=recipient_user_id,
        category=category,
        message_id=message_id,
        status="queued",
        scheduled_for=scheduled_for or ts,
    )
    db.add(job)
    db.flush()
    return job


def deliver_queued_notification(
    db,
    *,
    job_id: int,
    pregnancy_paused: bool = False,
    loss_confirmed: bool = False,
    now: datetime | None = None,
) -> NotificationJob:
    ts = _now(now)
    job = db.query(NotificationJob).filter(NotificationJob.id == job_id).first()
    if job is None:
        raise LookupError("notification_job_not_found")
    PartnerConnection = __import__("app.models.partner", fromlist=["PartnerConnection"]).PartnerConnection
    conn = db.query(PartnerConnection).filter(PartnerConnection.id == job.connection_id).first()

    should_suppress = (
        conn is None
        or conn.status == "disconnected"
        or not is_category_permitted(db, conn, job.category, now=ts)
        or (job.category == "pregnancy_updates" and (pregnancy_paused or loss_confirmed))
    )
    job.processed_at = ts
    if should_suppress:
        job.status = "suppressed"
        record_audit(db, actor_user_id=job.recipient_user_id, connection_id=job.connection_id, action="deliver_notification", outcome="suppressed", detail_code=f"suppressed:{job.category}")
    else:
        job.status = "delivered"
        record_audit(db, actor_user_id=job.recipient_user_id, connection_id=job.connection_id, action="deliver_notification", outcome="allowed", detail_code=f"delivered:{job.category}")
    return job
