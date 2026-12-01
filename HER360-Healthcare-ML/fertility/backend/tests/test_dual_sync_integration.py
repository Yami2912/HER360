import pathlib
import sys
from datetime import date, datetime, timedelta, timezone
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

REPO_ROOT = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "models" / "fertility").exists())
sys.path.insert(0, str(REPO_ROOT / "models" / "fertility" / "loss_sensitive_protocol"))
sys.path.insert(0, str(REPO_ROOT / "models" / "fertility" / "ovulation_predictor"))

import loss_protocol as lp  # noqa: E402
import ovulation_service as svc  # noqa: E402
from app.database import Base  # noqa: E402
from app.models import partner, permission, shared_activity  # noqa: F401, E402
from app.services.dual_sync import (  # noqa: E402
    create_invitation,
    create_shared_task,
    deliver_queued_notification,
    enqueue_notification,
    grant_category,
    is_category_permitted,
    list_partner_events,
    respond_to_invitation,
)
from app.services.dual_sync.contracts import (  # noqa: E402
    publish_ovulation_contract_event,
    publish_pregnancy_update_with_protocol,
)


@pytest.fixture()
def db_session(tmp_path):
    db_file = tmp_path / "test_dual_sync_integration.db"
    eng = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=eng)
    Base.metadata.create_all(bind=eng)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
        eng.dispose()


def _connect_pair(db, primary="u_primary", partner_id="u_partner"):
    t0 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    inv, _ = create_invitation(db, inviter_user_id=primary, invitee_user_id=partner_id, now=t0)
    _, conn = respond_to_invitation(db, invitation_id=inv.id, actor_user_id=partner_id, decision="accept", now=t0)
    db.commit()
    return conn, t0


def test_ovulation_predictor_contract_filters_payload_and_respects_pause(db_session):
    conn, t0 = _connect_pair(db_session)
    grant_category(db_session, conn, actor_user_id="u_primary", category="fertile_window_ovulation", now=t0)
    db_session.commit()

    art = {"model_version": "test-v0", "offset_days": -14.0, "interval_half_width_days": 2.0}
    pred_ok = svc.predict_ovulation(
        {
            "user_id": "u_primary",
            "last_period_date": "2026-11-20",
            "previous_cycle_lengths": [28, 28, 28],
            "reproductive_state": "cycle_tracking",
        },
        artefact=art,
        today=date(2026, 12, 1),
    )
    ev = publish_ovulation_contract_event(
        db_session,
        owner_user_id="u_primary",
        source_ref="pred_001",
        predictor_output=pred_ok,
        now=t0,
    )
    db_session.commit()
    assert ev.category == "fertile_window_ovulation"

    events = list_partner_events(db_session, partner_user_id="u_partner", now=t0)
    assert len(events) == 1

    pred_paused = svc.predict_ovulation(
        {
            "user_id": "u_primary",
            "last_period_date": "2026-11-20",
            "previous_cycle_lengths": [28, 28, 28],
            "reproductive_state": "paused",
        },
        artefact=art,
        today=date(2026, 12, 1),
    )
    with pytest.raises(PermissionError, match="ovulation_not_shareable_or_paused"):
        publish_ovulation_contract_event(
            db_session,
            owner_user_id="u_primary",
            source_ref="pred_002",
            predictor_output=pred_paused,
            now=t0,
        )


def test_loss_protocol_suppresses_pregnancy_updates_and_notifications(db_session):
    conn, t0 = _connect_pair(db_session)
    grant_category(db_session, conn, actor_user_id="u_primary", category="pregnancy_updates", now=t0)
    db_session.commit()

    store = lp.ProtocolStore()
    lp.register_pregnancy(store, "u_primary", actor="user", confirmation=True, now=t0)
    lp.confirm_loss(store, "u_primary", confirmation=True, actor="user", now=t0 + timedelta(hours=1), loss_date=date(2026, 11, 29))
    snap = lp.snapshot(store, "u_primary")

    with pytest.raises(PermissionError, match="pregnancy_paused_by_protocol"):
        publish_pregnancy_update_with_protocol(
            db_session,
            owner_user_id="u_primary",
            source_ref="preg_001",
            payload={"milestone_label": "week_12", "week_number": 12},
            protocol_snapshot=snap,
            now=t0 + timedelta(hours=2),
        )

    job = enqueue_notification(
        db_session,
        actor_user_id="u_primary",
        recipient_user_id="u_partner",
        category="pregnancy_updates",
        message_id="MSG_PREG_UPDATE",
        now=t0 + timedelta(hours=2),
    )
    db_session.commit()

    delivered = deliver_queued_notification(
        db_session,
        job_id=job.id,
        pregnancy_paused=True,
        loss_confirmed=True,
        now=t0 + timedelta(hours=2),
    )
    db_session.commit()
    assert delivered.status == "suppressed"


def test_ppd_defaults_off_and_partner_cannot_grant_or_create_tasks(db_session):
    conn, t0 = _connect_pair(db_session)
    assert is_category_permitted(db_session, conn, "ppd_information", now=t0) is False

    with pytest.raises(PermissionError, match="not_primary_user"):
        grant_category(db_session, conn, actor_user_id="u_partner", category="ppd_information", now=t0)

    with pytest.raises(PermissionError, match="no_active_primary_connection"):
        create_shared_task(db_session, owner_user_id="u_partner", title="Partner task", now=t0)
