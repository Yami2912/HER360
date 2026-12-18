"""
HER360: find gynaecologists near the user (v2). Google Maps, no OpenStreetMap, no API key, no server-side network call.

Give a typed place (city, area, pincode) or coordinates from the browser. The backend builds:
- embed_url: a Google Maps search ("gynaecologist near ...") that the page shows inside the screen in an <iframe>;
- maps_link: the same search, opened in the Google Maps website or app.
Google Maps does the searching in the user's browser, so the backend sends nothing anywhere.
Results shown by Google are listings, not recommendations or endorsements.
"""
from urllib.parse import quote_plus

ZOOM = ((2, 15), (5, 14), (10, 13))          # radius (km) up to -> map zoom; larger radii use 12


def _zoom(radius_km):
    return next((z for r, z in ZOOM if radius_km <= r), 12)


def _query(lat=None, lon=None, place=None):
    if lat is not None and lon is not None:
        return f"gynaecologist near {lat:.5f},{lon:.5f}"
    return f"gynaecologist near {place}"


def embed_url(query, radius_km=5):
    return f"https://maps.google.com/maps?q={quote_plus(query)}&z={_zoom(radius_km)}&output=embed"


def maps_search_link(lat=None, lon=None, place=None):
    if lat is not None and lon is not None:
        return f"https://www.google.com/maps/search/gynaecologist/@{lat},{lon},14z"
    return "https://www.google.com/maps/search/" + quote_plus(f"gynaecologist near {place}" if place else "gynaecologist near me")


def find_nearby(lat=None, lon=None, place=None, radius_km=5, **_):
    """Returns dict(status, provider, center, query, embed_url, maps_link, results=[], warnings, note)."""
    out = dict(feature="gynae_finder", status="success", provider="google_maps", center=None, results=[],
               warnings=[], version="v2")
    place = (place or "").strip() or None
    if lat is not None and lon is not None:
        out["center"] = dict(lat=lat, lon=lon, label="your location")
    elif place:
        out["center"] = dict(lat=None, lon=None, label=place)
    else:
        out.update(status="insufficient_data", maps_link=maps_search_link())
        out["warnings"].append(dict(code="NO_LOCATION", message="Share your location or type a city or pincode."))
        return out
    q = _query(lat, lon, place)
    out.update(query=q, embed_url=embed_url(q, radius_km), maps_link=maps_search_link(lat, lon, place))
    out["note"] = "Map and listings come from Google Maps; they are not recommendations. Needs internet."
    return out
