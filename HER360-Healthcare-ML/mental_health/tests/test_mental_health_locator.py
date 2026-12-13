from unittest.mock import patch
from mental_health.psychiatrist_locator import PsychiatristLocatorService, haversine_km
from mental_health.mental_health_coordinator_adapter import MentalHealthCoordinatorAdapter


def test_haversine_distance():
    d = haversine_km(19.1485, 72.9372, 19.1726, 72.9565)
    assert 2.5 <= d <= 4.5


def test_missing_location_returns_graceful_status():
    service = PsychiatristLocatorService(google_api_key="")
    res = service.find_nearby()
    assert res["status"] == "missing_location"
    assert res["results"] == []


def test_coordinator_adapter_preserves_core_fields():
    service = PsychiatristLocatorService(google_api_key="dummy-key")
    mock_clinics = [
        {
            "name": "MindCare Psychiatry Clinic",
            "contact": "+91-22-2595-0000",
            "timings": ["Mon-Sat: 10:00 AM - 8:00 PM"],
            "location": {"address": "Station Road, Bhandup West, Mumbai", "lat": 19.149, "lng": 72.938},
            "distance_km": 0.4,
            "map_url": "https://maps.google.com/?q=19.149,72.938",
        }
    ]

    with patch.object(service, "_search_google_places", return_value=mock_clinics):
        adapter = MentalHealthCoordinatorAdapter(locator_service=service)
        base_payload = {
            "coordinator_compat": "coordinator-draft-0.1",
            "cycle_phase": "luteal",
            "mental_health_checkin": {"mood": "anxious"},
        }
        enriched = adapter.enrich_payload(
            base_payload,
            lat=19.1485,
            lng=72.9372,
            high_distress_flag=True,
        )

    assert enriched["cycle_phase"] == "luteal"
    mh_aux = enriched["auxiliary_outputs"]["mental_health"]
    assert mh_aux["nearby_psychiatrists"]["status"] == "ok"
    assert mh_aux["nearby_psychiatrists"]["results"][0]["name"] == "MindCare Psychiatry Clinic"
    assert "urgent_support" in mh_aux
