import pathlib, sys
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "integration" / "services"))
import gynae_finder as gf   # noqa: E402


def test_place_gives_google_map_and_link():
    out = gf.find_nearby(place="Dadar, Mumbai", radius_km=5)
    assert out["status"] == "success" and out["provider"] == "google_maps" and out["center"]["label"] == "Dadar, Mumbai"
    assert out["embed_url"].startswith("https://maps.google.com/maps?q=gynaecologist+near+Dadar") and "output=embed" in out["embed_url"]
    assert out["maps_link"].startswith("https://www.google.com/maps/search/")


def test_coordinates_and_radius_set_the_zoom():
    near, far = gf.find_nearby(lat=19.0178, lon=72.8424, radius_km=2), gf.find_nearby(lat=19.0178, lon=72.8424, radius_km=20)
    assert "19.01780%2C72.84240" in near["embed_url"] and "z=15" in near["embed_url"] and "z=12" in far["embed_url"]
    assert near["center"]["label"] == "your location"


def test_no_network_and_no_openstreetmap():
    import requests
    with mock.patch.object(requests, "get", side_effect=AssertionError("no network")), \
         mock.patch.object(requests, "post", side_effect=AssertionError("no network")):
        assert gf.find_nearby(place="Pune")["status"] == "success"
    assert "openstreetmap" not in pathlib.Path(gf.__file__).read_text().lower().replace("no openstreetmap", "")


def test_no_location():
    out = gf.find_nearby()
    assert out["status"] == "insufficient_data" and "embed_url" not in out
