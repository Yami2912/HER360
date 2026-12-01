import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from sqlalchemy import or_

from app.config import settings
from app.models.partner import PartnerConnection, PartnerInvitation
from app.services.dual_sync.audit import record_audit
from app.services.dual_sync.permissions import initialize_default_permissions


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _now(now: datetime | None = None) -> datetime:
    return _as_utc(now) if now is not None else datetime.now(timezone.utc)


def _hash_token(raw_token: str) -> str:
    return hmac.new(settings.token_pepper.encode("utf-8"), raw_token.encode("utf-8"), hashlib.sha256).hexdigest()


def get_connection_for_user(db, user_id: str) -> PartnerConnection | None:
    return (
        db.query(PartnerConnection)
        .filter(
            or_(
                PartnerConnection.primary_user_id == user_id,
                PartnerConnection.partner_user_id == user_id,
            )
        )
        .order_by(PartnerConnection.id.desc())
        .first()
    )


def create_invitation(
    db,
    *,
    inviter_user_id: str,
    invitee_user_id: str,
    expires_in_hours: int | None = None,
    now: datetime | None = None,
) -> tuple[PartnerInvitation, str]:
    ts = _now(now)
    if inviter_user_id == invitee_user_id:
        record_audit(db, actor_user_id=inviter_user_id, action="invite_partner", outcome="denied", detail_code="self_invite_forbidden")
        raise ValueError("self_invite_forbidden")

    existing = get_connection_for_user(db, inviter_user_id)
    if existing and existing.status in ("active", "accepted_pending_permissions"):
        record_audit(db, actor_user_id=inviter_user_id, connection_id=existing.id, action="invite_partner", outcome="denied", detail_code="connection_already_exists")
        raise ValueError("connection_already_exists")

    ttl = expires_in_hours or settings.invitation_ttl_hours
    raw_token = secrets.token_urlsafe(24)
    inv = PartnerInvitation(
        inviter_user_id=inviter_user_id,
        invitee_user_id=invitee_user_id,
        token_hash=_hash_token(raw_token),
        status="invitation_pending",
        created_at=ts,
        expires_at=ts + timedelta(hours=ttl),
    )
    db.add(inv)
    db.flush()
    record_audit(db, actor_user_id=inviter_user_id, action="invite_partner", outcome="allowed", detail_code=f"invitation_created:{inv.id}")
    return inv, raw_token


def respond_to_invitation(
    db,
    *,
    invitation_id: int,
    actor_user_id: str,
    decision: str,
    invite_token: str | None = None,
    now: datetime | None = None,
) -> tuple[PartnerInvitation, PartnerConnection | None]:
    ts = _now(now)
    inv = db.query(PartnerInvitation).filter(PartnerInvitation.id == invitation_id).first()
    if inv is None:
        raise LookupError("invitation_not_found")
    if inv.invitee_user_id != actor_user_id:
        record_audit(db, actor_user_id=actor_user_id, action="respond_invitation", outcome="denied", detail_code="not_invitee")
        raise PermissionError("not_invitee")
    if inv.status != "invitation_pending":
        raise ValueError(f"invitation_not_pending:{inv.status}")
    if ts >= _as_utc(inv.expires_at):
        inv.status = "expired"
        record_audit(db, actor_user_id=actor_user_id, action="respond_invitation", outcome="denied", detail_code="invitation_expired")
        return inv, None
    if invite_token is not None and not hmac.compare_digest(inv.token_hash, _hash_token(invite_token)):
        record_audit(db, actor_user_id=actor_user_id, action="respond_invitation", outcome="denied", detail_code="invalid_token")
        raise PermissionError("invalid_token")

    inv.responded_at = ts
    if decision == "decline":
        inv.status = "declined"
        record_audit(db, actor_user_id=actor_user_id, action="respond_invitation", outcome="allowed", detail_code="invitation_declined")
        return inv, None

    inv.status = "accepted"
    conn = PartnerConnection(
        primary_user_id=inv.inviter_user_id,
        partner_user_id=inv.invitee_user_id,
        status="accepted_pending_permissions",
        created_at=ts,
    )
    db.add(conn)
    db.flush()
    initialize_default_permissions(db, conn.id)
    record_audit(
        db,
        actor_user_id=actor_user_id,
        connection_id=conn.id,
        action="respond_invitation",
        outcome="allowed",
        detail_code="invitation_accepted_permissions_default_off",
    )
    return inv, conn


def disconnect_partner(db, *, actor_user_id: str, now: datetime | None = None) -> PartnerConnection:
    ts = _now(now)
    conn = get_connection_for_user(db, actor_user_id)
    if conn is None or conn.status == "disconnected":
        raise LookupError("active_connection_not_found")
    if actor_user_id not in (conn.primary_user_id, conn.partner_user_id):
        raise PermissionError("not_connection_member")
    conn.status = "disconnected"
    conn.disconnected_at = ts
    conn.disconnected_by = actor_user_id
    record_audit(db, actor_user_id=actor_user_id, connection_id=conn.id, action="disconnect", outcome="allowed", detail_code="connection_disconnected")
    return conn
