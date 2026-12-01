from datetime import datetime, timedelta, timezone
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import create_app
from app.models.partner import DUAL_SYNC_CATEGORIES
from app.services.dual_sync import (
    create_invitation,
    deliver_queued_notification,
    enqueue_notification,
    respond_to_invitation,
)
from app.services.dual_sync.permissions import grant_category, revoke_category


@pytest.fixture()
def client_and_session(tmp_path):
    db_file = tmp_path / "test_dual_sync.db"
    eng = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=eng)
    Base.metadata.create_all(bind=eng)

    app = create_app()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    session = TestingSessionLocal()
    try:
        yield client, session
    finally:
        session.close()
        eng.dispose()


def test_invitation_accept_and_default_off_permissions(client_and_session):
    client, _ = client_and_session
    r = client.post("/partner/invitations", json={"invitee_user_id": "partner_1"}, headers={"X-User-Id": "user_1"})
    assert r.status_code == 201
    inv_id = r.json()["invitation_id"]

    acc = client.post(f"/partner/invitations/{inv_id}/respond", json={"decision": "accept"}, headers={"X-User-Id": "partner_1"})
    assert acc.status_code == 200
    assert acc.json()["status"] == "accepted_pending_permissions"

    perms = client.get("/partner/permissions", headers={"X-User-Id": "user_1"})
    assert perms.status_code == 200
    assert len(perms.json()["permissions"]) == len(DUAL_SYNC_CATEGORIES)
    assert all(p["state"] == "not_granted" for p in perms.json()["permissions"])


def test_invitation_decline_and_expiry(client_and_session):
    _, db = client_and_session
    t0 = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    inv, _ = create_invitation(db, inviter_user_id="u_a", invitee_user_id="u_b", expires_in_hours=24, now=t0)
    db.commit()

    declined_inv, conn = respond_to_invitation(db, invitation_id=inv.id, actor_user_id="u_b", decision="decline", now=t0 + timedelta(hours=1))
    db.commit()
    assert declined_inv.status == "declined"
    assert conn is None

    inv2, _ = create_invitation(db, inviter_user_id="u_c", invitee_user_id="u_d", expires_in_hours=24, now=t0)
    db.commit()
    exp_inv, conn2 = respond_to_invitation(db, invitation_id=inv2.id, actor_user_id="u_d", decision="accept", now=t0 + timedelta(hours=25))
    db.commit()
    assert exp_inv.status == "expired"
    assert conn2 is None


def test_category_isolation_revocation_and_notification_suppression(client_and_session):
    client, db = client_and_session
    r = client.post("/partner/invitations", json={"invitee_user_id": "p1"}, headers={"X-User-Id": "u1"})
    inv_id = r.json()["invitation_id"]
    client.post(f"/partner/invitations/{inv_id}/respond", json={"decision": "accept"}, headers={"X-User-Id": "p1"})

    # Grant only fertile_window_ovulation
    put_r = client.put("/partner/permissions/fertile_window_ovulation", json={}, headers={"X-User-Id": "u1"})
    assert put_r.status_code == 200
    assert put_r.json()["state"] == "granted"

    # Publish allowed ovulation event with extra private field that must be stripped
    ev_r = client.post(
        "/partner/events",
        json={
            "category": "fertile_window_ovulation",
            "source_ref": "ov_run_1",
            "payload": {"window_status": "open", "confidence_band": "moderate", "private_notes": "secret"},
        },
        headers={"X-User-Id": "u1"},
    )
    assert ev_r.status_code == 201
    assert ev_r.json()["safe_payload"] == {"window_status": "open", "confidence_band": "moderate"}

    # Partner can read ovulation event, but cannot publish pregnancy_loss_information without permission
    p_events = client.get("/partner/events", headers={"X-User-Id": "p1"})
    assert p_events.status_code == 200
    assert len(p_events.json()) == 1

    denied_loss = client.post(
        "/partner/events",
        json={"category": "pregnancy_loss_information", "source_ref": "loss_1", "payload": {"loss_support_shared": True}},
        headers={"X-User-Id": "u1"},
    )
    assert denied_loss.status_code == 403

    # Enqueue notification, revoke permission, then attempt delivery -> suppressed
    job = enqueue_notification(db, actor_user_id="u1", recipient_user_id="p1", category="fertile_window_ovulation", message_id="MSG_OV_1")
    db.commit()
    rev_r = client.delete("/partner/permissions/fertile_window_ovulation", headers={"X-User-Id": "u1"})
    assert rev_r.status_code == 200
    assert "future sharing" in rev_r.json()["notice"].lower()

    delivered_job = deliver_queued_notification(db, job_id=job.id)
    db.commit()
    assert delivered_job.status == "suppressed"

    # After revocation, partner sees no permitted events
    p_events_after = client.get("/partner/events", headers={"X-User-Id": "p1"})
    assert p_events_after.status_code == 200
    assert p_events_after.json() == []


def test_shared_task_and_disconnect(client_and_session):
    client, _ = client_and_session
    r = client.post("/partner/invitations", json={"invitee_user_id": "p2"}, headers={"X-User-Id": "u2"})
    inv_id = r.json()["invitation_id"]
    client.post(f"/partner/invitations/{inv_id}/respond", json={"decision": "accept"}, headers={"X-User-Id": "p2"})
    client.put("/partner/permissions/shared_tasks_activities", json={}, headers={"X-User-Id": "u2"})

    t = client.post("/partner/tasks", json={"title": "Pick up prenatal vitamins"}, headers={"X-User-Id": "u2"})
    assert t.status_code == 201
    task_id = t.json()["id"]

    ack = client.patch(f"/partner/tasks/{task_id}/acknowledge", headers={"X-User-Id": "p2"})
    assert ack.status_code == 200
    assert ack.json()["status"] == "acknowledged"
    assert ack.json()["acknowledged_by"] == "p2"

    disc = client.delete("/partner/connection", headers={"X-User-Id": "p2"})
    assert disc.status_code == 200
    assert disc.json()["status"] == "disconnected"

    post_disc = client.post("/partner/tasks", json={"title": "Should fail"}, headers={"X-User-Id": "u2"})
    assert post_disc.status_code == 403
