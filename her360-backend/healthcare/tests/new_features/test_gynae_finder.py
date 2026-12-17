import pathlib, sys
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "integration" / "services"))
import gynae_finder as gf   # noqa: E402

OVERPASS = {"elements": [
    {"type": "node", "lat": 19.0200, "lon": 72.8430, "tags": {"name": "Far Clinic", "healthcare": "doctor", "healthcare:speciality": "gynaecology"}},
    {"type": "way", "center": {"lat": 19.0180, "lon": 72.8425}, "tags": {"name": "Near Women's Hospital", "amenity": "hospital", "phone": "+91 22 0000"}},
    {"type": "node", "lat": 19.0180, "lon": 72.8425, "tags": {"name": "Near Women's Hospital"}},   # duplicate
    {"type": "node", "lat": 19.03, "lon": 72.84, "tags": {}},                                     # no name
]}

class R:
    def __init__(self, js): self._js = js
    def raise_for_status(self): pass
    def json(self): return self._js

def test_results_sorted_deduplicated_with_links():
    with mock.patch.object(gf.requests, "post", return_value=R(OVERPASS)):
        out = gf.find_nearby(lat=19.0178, lon=72.8424, radius_km=5)
    names = [r["name"] for r in out["results"]]
    assert out["status"] == "success" and names == ["Near Women's Hospital", "Far Clinic"]
    assert out["results"][0]["maps_link"].startswith("https://www.google.com/maps/") and out["maps_link"]

def test_place_is_geocoded():
    with mock.patch.object(gf, "geocode", return_value=(19.0178, 72.8424, "Dadar, Mumbai")), \
         mock.patch.object(gf.requests, "post", return_value=R({"elements": []})):
        out = gf.find_nearby(place="Dadar")
    assert out["center"]["label"] == "Dadar, Mumbai" and "NONE_FOUND" in {w["code"] for w in out["warnings"]}

def test_network_error_falls_back_to_maps_link():
    with mock.patch.object(gf.requests, "post", side_effect=ConnectionError("offline")):
        out = gf.find_nearby(lat=19.0, lon=72.8)
    assert out["status"] == "error" and out["maps_link"].startswith("https://www.google.com/maps/")

def test_no_location():
    assert gf.find_nearby()["status"] == "insufficient_data"
