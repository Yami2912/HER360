"""Tests for F4 Image-Abuse Shield: Pillar 1 (Smart Triage) and Pillar 2 (2-Hour Takedown Notice)."""
from fastapi.testclient import TestClient

from safety.backend.safety_app import app

client = TestClient(app)


def test_f4_triage_adult_leaked_instagram():
    r = client.post(
        "/safety/f4/triage",
        json={"age": 22, "situation": "leaked_online", "platform": "instagram", "has_original_copy": True},
    ).json()
    assert r["status"] == "success"
    assert r["feature"] == "safety_image_abuse_triage"
    res = r["result"]
    assert res["audience"] == "adult"
    assert res["platform"]["name"] == "Instagram"
    assert res["stopncii_guide"]["eligible"] is True
    assert "stopncii.org" in res["stopncii_guide"]["url"]
    assert res["never_upload_images"] is True
    assert res["needs_expert_review"] is True


def test_f4_triage_minor_hides_stopncii():
    r = client.post(
        "/safety/f4/triage",
        json={"age": 16, "situation": "blackmail_threat", "platform": "whatsapp", "has_original_copy": True},
    ).json()
    res = r["result"]
    assert res["audience"] == "minor"
    assert res["stopncii_guide"]["eligible"] is False
    assert res["stopncii_guide"]["url"] is None
    assert "1098" in res["stopncii_guide"]["reason"]


def test_f4_triage_adult_without_copy_not_eligible_for_stopncii():
    r = client.post(
        "/safety/f4/triage",
        json={"age": 24, "situation": "morphed_deepfake", "platform": "x", "has_original_copy": False},
    ).json()
    res = r["result"]
    assert res["stopncii_guide"]["eligible"] is False
    assert any(s["key"] == "deepfake_takedown" for s in res["immediate_priority_steps"])


def test_f4_takedown_notice_adult_cites_2_hour_rule():
    r = client.post(
        "/safety/f4/takedown-notice",
        json={
            "age": 23,
            "situation": "leaked_online",
            "platform": "instagram",
            "offending_url_or_handle": "https://instagram.com/p/example123",
            "incident_date": "17 Dec 2026, 21:00 IST",
        },
    ).json()
    assert r["status"] == "success"
    res = r["result"]
    assert "2 hours" in res["notice_body"]
    assert "Rule 3(2)(b)" in res["notice_body"]
    assert "https://instagram.com/p/example123" in res["notice_body"]
    assert len(res["ncrp_filing_checklist"]) >= 4
    assert res["official_portals"]["stopncii"] is not None
    assert res["never_upload_images"] is True


def test_f4_takedown_notice_minor_cites_pocso_and_hides_stopncii():
    r = client.post(
        "/safety/f4/takedown-notice",
        json={
            "age": 16,
            "situation": "morphed_deepfake",
            "platform": "telegram",
            "offending_url_or_handle": "@fake_channel_example",
        },
    ).json()
    res = r["result"]
    assert res["audience"] == "minor"
    assert "POCSO" in res["notice_body"]
    assert res["official_portals"]["stopncii"] is None
    assert r["warnings"][0]["code"] == "NEEDS_EXPERT_REVIEW"