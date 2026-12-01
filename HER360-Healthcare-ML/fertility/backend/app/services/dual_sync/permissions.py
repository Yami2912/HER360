from datetime import datetime, timezone
from app.models.partner import DUAL_SYNC_CATEGORIES, PartnerConnection
from app.models.permission import ConsentHistory, PartnerPermission
from app.services.dual_sync.audit import record_audit


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _now(now: datetime | None = None) -> datetime:
    return _as_utc(now) if now is not None else datetime.now(timezone.utc)


def initialize_default_permissions(db, connection_id: int) -> list[PartnerPermission]:
    existing = {
        p.category: p
        for p in db.query(PartnerPermission).filter(PartnerPermission.connection_id == connection_id).all()
    }
    created: list[PartnerPermission] = []
    for cat in DUAL_SYNC_CATEGORIES:
        if cat not in existing:
            perm = PartnerPermission(connection_id=connection_id, category=cat, state="not_granted")
            db.add(perm)
            created.append(perm)
        else:
            created.append(existing[cat])
    return created


def _sync_connection_activity_state(db, conn: PartnerConnection, now: datetime) -> None:
    if conn.status == "disconnected":
        return
    perms = db.query(PartnerPermission).filter(PartnerPermission.connection_id == conn.id).all()
    any_granted = False
    for p in perms:
        if p.state == "granted" and p.expires_at is not None and now >= _as_utc(p.expires_at):
            p.state = "expired"
            db.add(
                ConsentHistory(
                    connection_id=conn.id,
                    actor_user_id="system",
                    category=p.category,
                    action="expired",
                    expires_at=p.expires_at,
                    changed_at=now,
                )
            )
        if p.state == "granted":
            any_granted = True
    conn.status = "active" if any_granted else "accepted_pending_permissions"


def get_permissions(db, conn: PartnerConnection, actor_user_id: str, now: datetime | None = None) -> list[PartnerPermission]:
    ts = _now(now)
    perms = initialize_default_permissions(db, conn.id)
    _sync_connection_activity_state(db, conn, ts)
    record_audit(
        db,
        actor_user_id=actor_user_id,
        connection_id=conn.id,
        action="list_permissions",
        outcome="allowed",
        detail_code="permissions_read",
    )
    return sorted(perms, key=lambda item: DUAL_SYNC_CATEGORIES.index(item.category))


def grant_category(
    db,
    conn: PartnerConnection,
    *,
    actor_user_id: str,
    category: str,
    expires_at: datetime | None = None,
    now: datetime | None = None,
) -> PartnerPermission:
    ts = _now(now)
    if actor_user_id != conn.primary_user_id:
        record_audit(db, actor_user_id=actor_user_id, connection_id=conn.id, action="grant_permission", outcome="denied", detail_code="not_primary_user")
        raise PermissionError("not_primary_user")
    if category not in DUAL_SYNC_CATEGORIES:
        raise ValueError("unknown_category")
    if conn.status == "disconnected":
        record_audit(db, actor_user_id=actor_user_id, connection_id=conn.id, action="grant_permission", outcome="denied", detail_code="connection_disconnected")
        raise ValueError("connection_disconnected")

    initialize_default_permissions(db, conn.id)
    perm = (
        db.query(PartnerPermission)
        .filter(PartnerPermission.connection_id == conn.id, PartnerPermission.category == category)
        .one()
    )
    perm.state = "granted"
    perm.granted_at = ts
    perm.revoked_at = None
    perm.expires_at = _as_utc(expires_at) if expires_at is not None else None
    db.add(
        ConsentHistory(
            connection_id=conn.id,
            actor_user_id=actor_user_id,
            category=category,
            action="granted",
            expires_at=perm.expires_at,
            changed_at=ts,
        )
    )
    _sync_connection_activity_state(db, conn, ts)
    record_audit(db, actor_user_id=actor_user_id, connection_id=conn.id, action="grant_permission", outcome="allowed", detail_code=f"granted:{category}")
    return perm


def revoke_category(
    db,
    conn: PartnerConnection,
    *,
    actor_user_id: str,
    category: str,
    now: datetime | None = None,
) -> tuple[PartnerPermission, str]:
    ts = _now(now)
    if actor_user_id != conn.primary_user_id:
        record_audit(db, actor_user_id=actor_user_id, connection_id=conn.id, action="revoke_permission", outcome="denied", detail_code="not_primary_user")
        raise PermissionError("not_primary_user")
    if category not in DUAL_SYNC_CATEGORIES:
        raise ValueError("unknown_category")

    initialize_default_permissions(db, conn.id)
    perm = (
        db.query(PartnerPermission)
        .filter(PartnerPermission.connection_id == conn.id, PartnerPermission.category == category)
        .one()
    )
    perm.state = "revoked"
    perm.revoked_at = ts
    db.add(
        ConsentHistory(
            connection_id=conn.id,
            actor_user_id=actor_user_id,
            category=category,
            action="revoked",
            expires_at=perm.expires_at,
            changed_at=ts,
        )
    )
    _sync_connection_activity_state(db, conn, ts)
    record_audit(db, actor_user_id=actor_user_id, connection_id=conn.id, action="revoke_permission", outcome="allowed", detail_code=f"revoked:{category}")
    return perm, "Revocation applies to future sharing and notifications only; previously delivered content is not recalled."


def is_category_permitted(
    db,
    conn: PartnerConnection | None,
    category: str,
    now: datetime | None = None,
) -> bool:
    if conn is None or conn.status not in ("active", "accepted_pending_permissions"):
        return False
    if conn.status == "disconnected" or category not in DUAL_SYNC_CATEGORIES:
        return False
    ts = _now(now)
    perm = (
        db.query(PartnerPermission)
        .filter(PartnerPermission.connection_id == conn.id, PartnerPermission.category == category)
        .first()
    )
    if perm is None or perm.state != "granted":
        return False
    if perm.expires_at is not None and ts >= _as_utc(perm.expires_at):
        perm.state = "expired"
        _sync_connection_activity_state(db, conn, ts)
        return False
    return True
