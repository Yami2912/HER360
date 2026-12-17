from app import create_app
from extensions import db
from models import WomanProfile
from models_evidence_matching import RequirementEvidenceMatch, SchemeRequirement
from models_planner import PreparationPlan, PreparationTask


def _ensure_test_profile() -> int:
    profile = WomanProfile.query.filter_by(profile_name="Readiness Test Profile").first()
    if profile:
        return profile.id

    valid_cols = set(WomanProfile.__table__.columns.keys())
    candidate_kwargs = {
        "profile_name": "Readiness Test Profile",
        "age": 26,
        "state": "Maharashtra",
        "annual_income": 180000,
    }
    filtered_kwargs = {k: v for k, v in candidate_kwargs.items() if k in valid_cols}

    profile = WomanProfile(**filtered_kwargs)
    db.session.add(profile)
    db.session.commit()
    return profile.id


def test_readiness_endpoints_404_and_400():
    app = create_app()
    with app.app_context():
        db.create_all()
        client = app.test_client()
        pid = _ensure_test_profile()

        missing_profile_resp = client.get("/api/profiles/999999/readiness-report")
        assert missing_profile_resp.status_code == 404

        bad_ids_resp = client.get(f"/api/profiles/{pid}/readiness-report?opportunity_ids=abc")
        assert bad_ids_resp.status_code == 400


def test_readiness_evaluate_and_get_report_persistence():
    app = create_app()
    test_opp_ids = [9101, 9102]
    created_req_ids = []

    with app.app_context():
        db.create_all()
        client = app.test_client()
        pid = _ensure_test_profile()

        r1 = SchemeRequirement(
            opportunity_id=9101,
            requirement_code="REQ_PAN_TEST",
            requirement_type="identity",
            description="PAN card test requirement",
            mandatory=True,
            accepted_doc_types=["pan_card"],
            source_reference="Test Source A",
            confidence_status="confirmed",
        )
        r2 = SchemeRequirement(
            opportunity_id=9102,
            requirement_code="REQ_PAN_TEST",
            requirement_type="identity",
            description="PAN card test requirement",
            mandatory=True,
            accepted_doc_types=["pan_card"],
            source_reference="Test Source B",
            confidence_status="confirmed",
        )
        db.session.add_all([r1, r2])
        db.session.commit()
        created_req_ids = [r1.id, r2.id]

        try:
            eval_resp = client.post(
                f"/api/profiles/{pid}/readiness/evaluate",
                json={
                    "opportunity_ids": test_opp_ids,
                    "available_days": 10,
                    "available_budget": 100.0,
                },
            )
            assert eval_resp.status_code == 200
            eval_data = eval_resp.get_json()
            assert eval_data["profile_id"] == pid
            assert eval_data["total_requirements"] == 2
            assert eval_data["supported_count"] == 0
            assert eval_data["actionable_count"] == 2
            assert eval_data["preparation_plan"]["duplicate_actions_avoided"] == 1
            assert "disclaimer" in eval_data

            plan_id = eval_data["plan_id"]
            assert plan_id is not None

            get_resp = client.get(f"/api/profiles/{pid}/readiness-report?opportunity_ids=9101,9102")
            assert get_resp.status_code == 200
            get_data = get_resp.get_json()
            assert get_data["profile_id"] == pid
            assert get_data["report"]["total_requirements"] == 2
        finally:
            RequirementEvidenceMatch.query.filter_by(profile_id=pid).filter(
                RequirementEvidenceMatch.opportunity_id.in_(test_opp_ids)
            ).delete(synchronize_session=False)
            if created_req_ids:
                SchemeRequirement.query.filter(SchemeRequirement.id.in_(created_req_ids)).delete(
                    synchronize_session=False
                )
            plans = PreparationPlan.query.filter_by(profile_id=pid).all()
            for p in plans:
                if p.opportunity_ids == test_opp_ids:
                    db.session.delete(p)
            db.session.commit()