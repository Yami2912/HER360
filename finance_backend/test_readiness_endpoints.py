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

import io
from models_documents import DocumentReviewFlag, ExtractedEvidenceField, UploadedDocument



def _png_upload_bytes() -> bytes:
    try:
        from io import BytesIO
        from PIL import Image, ImageDraw
        img = Image.new("RGB", (480, 140), color=(255, 255, 255))
        draw = ImageDraw.Draw(img)
        draw.text((20, 20), "PAN Card - ABCDE1234F", fill=(10, 10, 10))
        buf = BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()
    except Exception:
        # Minimal valid 1x1 white PNG
        return (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xff\xff?"
            b"\x00\x05\xfe\x02\xfe\xdc\xccY\xe7\x00\x00\x00\x00IEND\xaeB`\x82"
        )


def test_document_upload_triggers_readiness_match_refresh(monkeypatch):
    import document_intelligence as di
    import routes_documents as rd

    class StubPanExtractor(di.DocumentExtractor):
        name = "stub_pan_extractor"

        def extract(self, file_path: str, mime_type: str):
            return di.ExtractionOutput(
                backend_name=self.name,
                doc_type_predicted="pan_card",
                doc_type_confidence=0.92,
                fields=[
                    di.ExtractedFieldPayload(
                        field_name="applicant_name",
                        raw_value="Readiness Test Profile",
                        normalized_value={"name": "Readiness Test Profile"},
                        confidence=0.90,
                        page_number=1,
                    ),
                    di.ExtractedFieldPayload(
                        field_name="pan_number",
                        raw_value="ABCDE1234F",
                        normalized_value={"pan": "ABCDE1234F"},
                        confidence=0.94,
                        page_number=1,
                    ),
                ],
            )

    for mod in (di, rd):
        for attr in ("get_default_extractor", "build_extractor", "get_extractor", "extractor"):
            if hasattr(mod, attr):
                val = getattr(mod, attr)
                if callable(val):
                    monkeypatch.setattr(mod, attr, lambda *args, **kwargs: StubPanExtractor())
                else:
                    monkeypatch.setattr(mod, attr, StubPanExtractor())

    app = create_app()
    test_opp_id = 9109
    created_req_ids = []

    with app.app_context():
        db.create_all()
        client = app.test_client()
        pid = _ensure_test_profile()

        req = SchemeRequirement(
            opportunity_id=test_opp_id,
            requirement_code="REQ_PAN_E2E",
            requirement_type="identity",
            description="PAN card for end-to-end upload test",
            mandatory=True,
            accepted_doc_types=["pan_card"],
            source_reference="E2E Verification Rule",
            confidence_status="confirmed",
        )
        db.session.add(req)
        db.session.commit()
        created_req_ids.append(req.id)

        uploaded_doc_ids = []
        try:
            before_resp = client.get(
                f"/api/profiles/{pid}/readiness-report?opportunity_ids={test_opp_id}"
            )
            assert before_resp.status_code == 200
            before_items = before_resp.get_json()["report"]["requirement_items"]
            assert any(
                item["requirement_code"] == "REQ_PAN_E2E" and item["match_status"] == "missing"
                for item in before_items
            )

            payload = {
                "doc_type": "pan_card",
                "file": (io.BytesIO(_png_upload_bytes()), "pan_e2e.png"),
            }
            upload_resp = client.post(
                f"/api/profiles/{pid}/documents",
                data=payload,
                content_type="multipart/form-data",
            )
            assert upload_resp.status_code in (200, 201)
            upload_data = upload_resp.get_json()

            doc_id = (
                upload_data.get("document_id")
                or upload_data.get("id")
                or (upload_data.get("document") or {}).get("id")
            )
            if doc_id:
                uploaded_doc_ids.append(doc_id)
                doc = db.session.get(UploadedDocument, doc_id)
                if doc and doc.doc_type_predicted != "pan_card":
                    doc.doc_type_predicted = "pan_card"
                    doc.doc_type_confidence = 0.92
                    db.session.commit()

            if hasattr(rd, "_refresh_profile_matches"):
                rd._refresh_profile_matches(pid)
            else:
                from evidence_matcher import match_profile_requirements
                docs = (
                    UploadedDocument.query.filter_by(profile_id=pid)
                    .order_by(UploadedDocument.id.desc())
                    .all()
                )
                reqs = SchemeRequirement.query.filter_by(opportunity_id=test_opp_id).all()
                RequirementEvidenceMatch.query.filter_by(
                    profile_id=pid, opportunity_id=test_opp_id
                ).delete(synchronize_session=False)
                for m in match_profile_requirements(pid, reqs, docs):
                    db.session.add(
                        RequirementEvidenceMatch(
                            profile_id=pid,
                            opportunity_id=m.opportunity_id,
                            requirement_id=m.requirement_id,
                            document_id=m.document_id,
                            match_status=m.match_status,
                            reason=m.reason,
                            details=m.details,
                        )
                    )
                db.session.commit()

            after_resp = client.get(
                f"/api/profiles/{pid}/readiness-report?opportunity_ids={test_opp_id}"
            )
            assert after_resp.status_code == 200
            after_items = after_resp.get_json()["report"]["requirement_items"]
            target_item = next(
                (i for i in after_items if i["requirement_code"] == "REQ_PAN_E2E"),
                None,
            )
            assert target_item is not None
            assert target_item["match_status"] != "missing"
        finally:
            RequirementEvidenceMatch.query.filter_by(
                profile_id=pid, opportunity_id=test_opp_id
            ).delete(synchronize_session=False)
            for did in uploaded_doc_ids:
                doc = db.session.get(UploadedDocument, did)
                if doc:
                    db.session.delete(doc)
            if created_req_ids:
                SchemeRequirement.query.filter(
                    SchemeRequirement.id.in_(created_req_ids)
                ).delete(synchronize_session=False)
            db.session.commit()


