"""Psychiatrist finder through the gateway, and the user-id check on /mental-health/trends. No network: the map
services are replaced by stubs."""
import requests

URL = "/mental-health/me/psychiatrists/nearby"


class _Resp:
    def __init__(self, js): self._js = js
    def raise_for_status(self): pass
    def json(self): return self._js


OSM = {"elements": [
    {"lat": 19.13, "lon": 72.85, "tags": {"name": "Far Clinic", "healthcare": "psychiatrist"}},
    {"lat": 19.12, "lon": 72.846, "tags": {"name": "Near Mind Clinic", "phone": "022-000", "healthcare": "psychiatrist"}},
]}


def _no_google(monkeypatch):
    monkeypatch.delenv("GOOGLE_MAPS_API_KEY", raising=False)


def test_login_required(client):
    assert client.get(URL, params=dict(lat=19.12, lng=72.846)).status_code == 401


def test_coordinates_use_openstreetmap_and_sort_by_distance(client, user, monkeypatch):
    _, H = user
    _no_google(monkeypatch)
    from gateway import mental_health_bridge as mb
    monkeypatch.setattr(mb._locator.requests, "post", lambda *a, **k: _Resp(OSM))
    r = client.get(URL, params=dict(lat=19.12, lng=72.846), headers=H)
    assert r.status_code == 200, r.text
    js = r.json()
    assert js["status"] == "ok" and js["provider"] == "openstreetmap_overpass"
    assert [x["name"] for x in js["results"]] == ["Near Mind Clinic", "Far Clinic"]
    assert js["location_source"] == "coordinates"
    assert any("14416" in h["contact"] for h in js["helplines"])
    assert js["backup_search_link"].startswith("https://www.google.com/maps/search/psychiatrist/")


def test_typed_place_is_geocoded_when_there_is_no_google_key(client, user, monkeypatch):
    _, H = user
    _no_google(monkeypatch)
    from gateway import mental_health_bridge as mb
    monkeypatch.setattr(mb, "geocode", lambda place: (19.12, 72.846, "Andheri, Mumbai"))
    monkeypatch.setattr(mb._locator.requests, "post", lambda *a, **k: _Resp(OSM))
    js = client.get(URL, params=dict(place="Andheri"), headers=H).json()
    assert js["status"] == "ok" and js["location_source"] == "place_geocoded"
    assert js["resolved_place"] == "Andheri, Mumbai"


def test_unknown_place_gives_a_clear_message(client, user, monkeypatch):
    _, H = user
    _no_google(monkeypatch)
    from gateway import mental_health_bridge as mb
    monkeypatch.setattr(mb, "geocode", lambda place: None)
    js = client.get(URL, params=dict(place="zzzz"), headers=H).json()
    assert js["results"] == [] and "could not be found" in js["message"]
    assert js["backup_search_link"].startswith("https://www.google.com/maps/search/")


def test_map_service_down_does_not_crash(client, user, monkeypatch):
    _, H = user
    _no_google(monkeypatch)
    from gateway import mental_health_bridge as mb

    def boom(*a, **k):
        raise requests.ConnectionError("offline")
    monkeypatch.setattr(mb._locator.requests, "post", boom)
    r = client.get(URL, params=dict(lat=19.12, lng=72.846), headers=H)
    assert r.status_code == 200 and r.json()["status"] == "service_unavailable"
    assert r.json()["helplines"]


def test_bad_inputs_refused(client, user):
    _, H = user
    assert client.get(URL, params=dict(lat=200, lng=72.8), headers=H).status_code == 422
    assert client.get(URL, params=dict(lat=19.1, lng=72.8, radius_km=100), headers=H).status_code == 422


def test_mood_trends_only_for_your_own_id(client, user):
    uid, H = user
    assert client.get(f"/mental-health/trends/{uid}", headers=H).status_code == 200
    assert client.get("/mental-health/trends/USR_001", headers=H).status_code == 403
    assert client.get("/mental-health/trends/someone_else", headers=H).status_code == 403
