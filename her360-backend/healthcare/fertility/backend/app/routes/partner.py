import json
from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.dual_sync import (
    NotificationEnqueueRequest,
    NotificationJobOut,
    SharedEventOut,
    SharedEventPublishRequest,
    SharedTaskCreate,
    SharedTaskOut,
)
from app.schemas.partner import (
    ConnectionResponse,
    InvitationCreate,
    InvitationCreatedResponse,
    InvitationRespondRequest,
)
from app.schemas.permission import CategoryPermissionItem, PermissionGrantRequest, PermissionListResponse
from app.services.dual_sync import (
    acknowledge_shared_task,
    create_invitation,
    create_shared_task,
    deliver_queued_notification,
    disconnect_partner,
    enqueue_notification,
    get_connection_for_user,
    get_permissions,
    grant_category,
    list_partner_events,
    publish_shared_event,
    respond_to_invitation,
    revoke_category,
)

router = APIRouter(prefix="/partner", tags=["dual-sync-partner"])


def require_actor_user_id(x_user_id: str | None = Header(default=None, alias="X-User-Id")) -> str:
    if not x_user_id or not x_user_id.strip():
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="missing_user_identity")
    return x_user_id.strip()


@router.post("/invitations", response_model=InvitationCreatedResponse, status_code=status.HTTP_201_CREATED)
def post_invitation(
    body: InvitationCreate,
    user_id: str = Depends(require_actor_user_id),
    db: Session = Depends(get_db),
):
    try:
        inv, raw_token = create_invitation(
            db,
            inviter_user_id=user_id,
            invitee_user_id=body.invitee_user_id,
            expires_in_hours=body.expires_in_hours,
        )
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return InvitationCreatedResponse(
        invitation_id=inv.id,
        invite_token=raw_token,
        inviter_user_id=inv.inviter_user_id,
        invitee_user_id=inv.invitee_user_id,
        status=inv.status,
        expires_at=inv.expires_at,
    )


@router.post("/invitations/{invitation_id}/respond", response_model=ConnectionResponse)
def post_invitation_respond(
    invitation_id: int,
    body: InvitationRespondRequest,
    user_id: str = Depends(require_actor_user_id),
    db: Session = Depends(get_db),
):
    try:
        inv, conn = respond_to_invitation(
            db,
            invitation_id=invitation_id,
            actor_user_id=user_id,
            decision=body.decision,
            invite_token=body.invite_token,
        )
        db.commit()
    except LookupError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if conn is None:
        return ConnectionResponse(status=inv.status)
    return ConnectionResponse(
        connection_id=conn.id,
        primary_user_id=conn.primary_user_id,
        partner_user_id=conn.partner_user_id,
        status=conn.status,
        created_at=conn.created_at,
        disconnected_at=conn.disconnected_at,
    )


@router.get("/connection", response_model=ConnectionResponse)
def get_connection(
    user_id: str = Depends(require_actor_user_id),
    db: Session = Depends(get_db),
):
    conn = get_connection_for_user(db, user_id)
    if conn is None:
        return ConnectionResponse(status="not_connected")
    return ConnectionResponse(
        connection_id=conn.id,
        primary_user_id=conn.primary_user_id,
        partner_user_id=conn.partner_user_id,
        status=conn.status,
        created_at=conn.created_at,
        disconnected_at=conn.disconnected_at,
    )


@router.delete("/connection", response_model=ConnectionResponse)
def delete_connection(
    user_id: str = Depends(require_actor_user_id),
    db: Session = Depends(get_db),
):
    try:
        conn = disconnect_partner(db, actor_user_id=user_id)
        db.commit()
    except LookupError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    return ConnectionResponse(
        connection_id=conn.id,
        primary_user_id=conn.primary_user_id,
        partner_user_id=conn.partner_user_id,
        status=conn.status,
        created_at=conn.created_at,
        disconnected_at=conn.disconnected_at,
    )


@router.get("/permissions", response_model=PermissionListResponse)
def list_permissions(
    user_id: str = Depends(require_actor_user_id),
    db: Session = Depends(get_db),
):
    conn = get_connection_for_user(db, user_id)
    if conn is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="connection_not_found")
    perms = get_permissions(db, conn, actor_user_id=user_id)
    db.commit()
    return PermissionListResponse(
        connection_id=conn.id,
        permissions=[
            CategoryPermissionItem(
                category=p.category,
                state=p.state,
                granted_at=p.granted_at,
                revoked_at=p.revoked_at,
                expires_at=p.expires_at,
            )
            for p in perms
        ],
    )


@router.put("/permissions/{category}", response_model=CategoryPermissionItem)
def put_permission(
    category: str,
    body: PermissionGrantRequest,
    user_id: str = Depends(require_actor_user_id),
    db: Session = Depends(get_db),
):
    conn = get_connection_for_user(db, user_id)
    if conn is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="connection_not_found")
    try:
        perm = grant_category(db, conn, actor_user_id=user_id, category=category, expires_at=body.expires_at)
        db.commit()
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return CategoryPermissionItem(
        category=perm.category,
        state=perm.state,
        granted_at=perm.granted_at,
        revoked_at=perm.revoked_at,
        expires_at=perm.expires_at,
    )


@router.delete("/permissions/{category}", response_model=PermissionListResponse)
def delete_permission(
    category: str,
    user_id: str = Depends(require_actor_user_id),
    db: Session = Depends(get_db),
):
    conn = get_connection_for_user(db, user_id)
    if conn is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="connection_not_found")
    try:
        _, notice = revoke_category(db, conn, actor_user_id=user_id, category=category)
        perms = get_permissions(db, conn, actor_user_id=user_id)
        db.commit()
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return PermissionListResponse(
        connection_id=conn.id,
        permissions=[
            CategoryPermissionItem(
                category=p.category,
                state=p.state,
                granted_at=p.granted_at,
                revoked_at=p.revoked_at,
                expires_at=p.expires_at,
            )
            for p in perms
        ],
        notice=notice,
    )


@router.post("/events", response_model=SharedEventOut, status_code=status.HTTP_201_CREATED)
def post_shared_event(
    body: SharedEventPublishRequest,
    user_id: str = Depends(require_actor_user_id),
    db: Session = Depends(get_db),
):
    try:
        ev = publish_shared_event(
            db,
            owner_user_id=user_id,
            category=body.category,
            source_ref=body.source_ref,
            payload=body.payload,
            pregnancy_paused=body.pregnancy_paused,
            loss_confirmed=body.loss_confirmed,
        )
        db.commit()
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    return SharedEventOut(
        id=ev.id,
        category=ev.category,
        source_ref=ev.source_ref,
        safe_payload=json.loads(ev.safe_payload_json),
        created_at=ev.created_at,
    )


@router.get("/events", response_model=list[SharedEventOut])
def get_shared_events(
    category: str | None = None,
    user_id: str = Depends(require_actor_user_id),
    db: Session = Depends(get_db),
):
    try:
        rows = list_partner_events(db, partner_user_id=user_id, category=category)
        db.commit()
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    return [
        SharedEventOut(
            id=r.id,
            category=r.category,
            source_ref=r.source_ref,
            safe_payload=json.loads(r.safe_payload_json),
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.post("/tasks", response_model=SharedTaskOut, status_code=status.HTTP_201_CREATED)
def post_shared_task(
    body: SharedTaskCreate,
    user_id: str = Depends(require_actor_user_id),
    db: Session = Depends(get_db),
):
    try:
        task = create_shared_task(db, owner_user_id=user_id, title=body.title, due_at=body.due_at)
        db.commit()
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    return SharedTaskOut(
        id=task.id,
        title=task.title,
        due_at=task.due_at,
        status=task.status,
        acknowledged_at=task.acknowledged_at,
        acknowledged_by=task.acknowledged_by,
    )


@router.patch("/tasks/{task_id}/acknowledge", response_model=SharedTaskOut)
def patch_acknowledge_task(
    task_id: int,
    user_id: str = Depends(require_actor_user_id),
    db: Session = Depends(get_db),
):
    try:
        task = acknowledge_shared_task(db, task_id=task_id, partner_user_id=user_id)
        db.commit()
    except LookupError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    return SharedTaskOut(
        id=task.id,
        title=task.title,
        due_at=task.due_at,
        status=task.status,
        acknowledged_at=task.acknowledged_at,
        acknowledged_by=task.acknowledged_by,
    )


@router.post("/notifications", response_model=NotificationJobOut, status_code=status.HTTP_201_CREATED)
def post_enqueue_notification(
    body: NotificationEnqueueRequest,
    user_id: str = Depends(require_actor_user_id),
    db: Session = Depends(get_db),
):
    try:
        job = enqueue_notification(
            db,
            actor_user_id=user_id,
            recipient_user_id=body.recipient_user_id,
            category=body.category,
            message_id=body.message_id,
            scheduled_for=body.scheduled_for,
        )
        db.commit()
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    return NotificationJobOut(
        id=job.id,
        recipient_user_id=job.recipient_user_id,
        category=job.category,
        message_id=job.message_id,
        status=job.status,
        scheduled_for=job.scheduled_for,
        processed_at=job.processed_at,
    )


@router.post("/notifications/{job_id}/deliver", response_model=NotificationJobOut)
def post_deliver_notification(
    job_id: int,
    pregnancy_paused: bool = False,
    loss_confirmed: bool = False,
    db: Session = Depends(get_db),
):
    try:
        job = deliver_queued_notification(
            db,
            job_id=job_id,
            pregnancy_paused=pregnancy_paused,
            loss_confirmed=loss_confirmed,
        )
        db.commit()
    except LookupError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return NotificationJobOut(
        id=job.id,
        recipient_user_id=job.recipient_user_id,
        category=job.category,
        message_id=job.message_id,
        status=job.status,
        scheduled_for=job.scheduled_for,
        processed_at=job.processed_at,
    )
