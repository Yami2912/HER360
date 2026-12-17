from app.models.shared_activity import DualSyncAudit


def record_audit(
    db,
    *,
    actor_user_id: str,
    action: str,
    outcome: str,
    detail_code: str,
    connection_id: int | None = None,
) -> DualSyncAudit:
    entry = DualSyncAudit(
        actor_user_id=actor_user_id,
        connection_id=connection_id,
        action=action,
        outcome=outcome,
        detail_code=detail_code,
    )
    db.add(entry)
    return entry
