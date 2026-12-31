"""Partner sharing through the gateway: connects Yami's participation.py (27 Dec) and closes two gaps.

Her files are unchanged; this file only calls them. It is included BEFORE her /partner router, so the two routes
that exist in both places are answered here.

GET  /partner/dashboard        what the logged-in partner may see right now (get_partner_dashboard)
GET  /partner/transparency     for her: what each sharing category includes, leaves out, and who allowed it when
                               (get_permission_transparency)
POST /partner/notifications/{job_id}/deliver   her route had no user check: any logged-in user could deliver any
                               reminder by its number. Here only the two people in that connection can.
POST /partner/events           unchanged, except that a loss is read from her own profile

Loss: her module stops pregnancy updates only when the caller says loss_confirmed=true. The gateway knows the state
(PUT /integrated/me/reproductive-state), so it is filled in here and cannot be forgotten.
"""
from fastapi import APIRouter, Depends, HTTPException

import her360_db as hc_db
from app.database import get_db
from app.models.partner import PartnerConnection
from app.models.shared_activity import NotificationJob
from app.routes import partner as routes
from app.schemas.dual_sync import NotificationJobOut, SharedEventOut, SharedEventPublishRequest
from app.services.dual_sync import get_connection_for_user, get_permissions
from app.services.dual_sync.participation import get_partner_dashboard, get_permission_transparency
from gateway.accounts import current_user

router = APIRouter(prefix="/partner", tags=["dual-sync-partner"])


def _loss(user_id):
    u = hc_db.get_user(user_id)
    return bool(u) and u["reproductive_state"] == "loss_confirmed"


@router.get("/dashboard")
def dashboard(uid: str = Depends(current_user), db=Depends(get_db)):
    """Only what she allows at this moment; a category she turned off disappears at once."""
    try:
        out = get_partner_dashboard(db, partner_user_id=uid)
        db.commit()                                        # reading can mark a permission as expired
        return out
    except PermissionError as e:
        db.rollback()
        raise HTTPException(403, str(e))


@router.get("/transparency")
def transparency(uid: str = Depends(current_user), db=Depends(get_db)):
    """What is shared, field by field. Expired permissions are marked first, otherwise they would still read 'granted'."""
    conn = get_connection_for_user(db, uid)
    if conn is not None and conn.primary_user_id == uid and conn.status != "disconnected":
        get_permissions(db, conn, actor_user_id=uid)
        db.commit()
    try:
        return get_permission_transparency(db, primary_user_id=uid)
    except LookupError as e:
        raise HTTPException(404, str(e))


@router.post("/events", response_model=SharedEventOut, status_code=201)
def publish(body: SharedEventPublishRequest, uid: str = Depends(current_user), db=Depends(get_db)):
    body = body.model_copy(update={"loss_confirmed": body.loss_confirmed or _loss(uid)})
    return routes.post_shared_event(body=body, user_id=uid, db=db)


@router.post("/notifications/{job_id}/deliver", response_model=NotificationJobOut)
def deliver(job_id: int, pregnancy_paused: bool = False, loss_confirmed: bool = False,
            uid: str = Depends(current_user), db=Depends(get_db)):
    job = db.get(NotificationJob, job_id)
    conn = db.get(PartnerConnection, job.connection_id) if job else None
    if conn is None or uid not in (conn.primary_user_id, conn.partner_user_id):
        raise HTTPException(404, "notification_job_not_found")       # same answer as a number that does not exist
    return routes.post_deliver_notification(job_id=job_id, pregnancy_paused=pregnancy_paused,
                                            loss_confirmed=loss_confirmed or _loss(conn.primary_user_id), db=db)
