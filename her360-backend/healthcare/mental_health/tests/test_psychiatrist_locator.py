from unittest.mock import patch
from mental_health.psychiatrist_locator import PsychiatristLocatorService, haversine_km
from mental_health.mental_health_coordinator_adapter import MentalHealthCoordinatorAdapter


def test_haversine_distance():
    km = haversine_km(19.0655, 73.0092, 19.0330, 73.0297)
    assert km > 0


def test_missing_location_returns_graceful_status():
    service = PsychiatristLocatorService(google_api_key="")
    res = service.find_nearby()
    assert res["status"] == "missing_location"
    assert res["results"] == []


def test_adapter_enriches_payload_and_keeps_core_fields():
    service = PsychiatristLocatorService(google_api_key="test-key")
    sample_clinics = [
        {
            "name": "CalmMind Psychiatry Clinic",
            "contact": "+91-22-0000-0000",
            "timings": ["Mon-Sat: 10:00 AM - 7:00 PM"],
            "location": {"address": "Sector 17, Vashi, Navi Mumbai", "lat": 19.0745, "lng": 72.9978},
            "distance_km": 1.6,
            "map_url": "https://maps.google.com/?q=19.0745,72.9978",
        }
    ]

    with patch.object(service, "_search_google_places", return_value=sample_clinics):
        adapter = MentalHealthCoordinatorAdapter(locator_service=service)
        base_payload = {
            "coordinator_compat": "coordinator-draft-0.1",
            "cycle_phase": "luteal",
        }
        out = adapter.attach_nearby_psychiatrists(
            base_payload, lat=19.0655, lng=73.0092, high_distress=True
        )

    assert out["cycle_phase"] == "luteal"
    mh = out["auxiliary_outputs"]["mental_health"]
    assert mh["nearby_psychiatrists"]["results"][0]["name"] == "CalmMind Psychiatry Clinic"
    assert "crisis_support" in mh
