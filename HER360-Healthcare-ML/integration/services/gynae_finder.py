"""
HER360: find gynaecologists near the user (v1). Free OpenStreetMap services, no API key.

1. A typed place (city, area, pincode) is turned into coordinates with Nominatim (OpenStreetMap's geocoder).
2. Overpass (OpenStreetMap's query service) is asked for places tagged with a gynaecology/obstetrics speciality,
   plus doctors, clinics and hospitals whose names suggest women's care, within the radius.
3. Results are sorted by straight-line distance; each has an "open in Google Maps" link. A Google Maps search for
   "gynaecologist near me" around the point is always returned as a backup, because OpenStreetMap coverage varies.

Usage policies: Nominatim allows about 1 request per second with an identifying User-Agent; Overpass is a shared
public service. Both suit a demo; a production app should use its own instance or a paid places API.
Results are listings, not recommendations or endorsements.
"""
import math
from urllib.parse import quote_plus

import requests

UA = {"User-Agent": "HER360-student-project/1.0 (healthcare demo)"}
NOMINATIM = "https://nominatim.openstreetmap.org/search"
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]
NAME_HINT = "(?i)(gyn|gynaec|gynec|obst|matern|women|woman|mahila|stree|ivf|fertility|mother|nursing home)"


def _km(lat1, lon1, lat2, lon2):
    p = math.pi / 180
    a = (math.sin((lat2 - lat1) * p / 2) ** 2 +
         math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2)
    return 12742 * math.asin(math.sqrt(a))


def maps_search_link(lat=None, lon=None, place=None):
    if lat is not None and lon is not None:
        return f"https://www.google.com/maps/search/gynaecologist/@{lat},{lon},14z"
    return "https://www.google.com/maps/search/" + quote_plus(f"gynaecologist near {place}" if place else "gynaecologist near me")


def geocode(place, timeout=10):
    r = requests.get(NOMINATIM, params=dict(q=place, format="json", limit=1, countrycodes="in"), headers=UA, timeout=timeout)
    r.raise_for_status(); js = r.json()
    if not js:
        r = requests.get(NOMINATIM, params=dict(q=place, format="json", limit=1), headers=UA, timeout=timeout)
        r.raise_for_status(); js = r.json()
    if not js: return None
    return float(js[0]["lat"]), float(js[0]["lon"]), js[0].get("display_name")


def _query(lat, lon, radius_m):
    a = f"(around:{radius_m},{lat},{lon})"
    return f"""[out:json][timeout:25];
(
  nwr["healthcare:speciality"~"gynaecology|obstetrics|gynecology"]{a};
  nwr["healthcare"~"doctor|clinic|hospital|centre"]["name"~"{NAME_HINT}"]{a};
  nwr["amenity"~"doctors|clinic|hospital"]["name"~"{NAME_HINT}"]{a};
);
out center tags 60;"""


def find_nearby(lat=None, lon=None, place=None, radius_km=5, limit=15, timeout=25):
    """Give lat/lon (from the browser) or a typed place. Returns dict(status, center, results, maps_link, note)."""
    out = dict(feature="gynae_finder", status="success", center=None, results=[], warnings=[], version="v1")
    try:
        if (lat is None or lon is None) and place:
            g = geocode(place)
            if g is None:
                out.update(status="not_found", maps_link=maps_search_link(place=place))
                out["warnings"].append(dict(code="PLACE_NOT_FOUND", message=f"Could not find '{place}'. Try a city or pincode."))
                return out
            lat, lon, label = g; out["center"] = dict(lat=lat, lon=lon, label=label)
        elif lat is not None and lon is not None:
            out["center"] = dict(lat=lat, lon=lon, label="your location")
        else:
            out.update(status="insufficient_data", maps_link=maps_search_link())
            out["warnings"].append(dict(code="NO_LOCATION", message="Share your location or type a city or pincode."))
            return out
        out["maps_link"] = maps_search_link(lat, lon)
        js, last_err = None, None
        for url in OVERPASS:
            try:
                r = requests.post(url, data=dict(data=_query(lat, lon, int(radius_km * 1000))), headers=UA, timeout=timeout)
                r.raise_for_status(); js = r.json(); break
            except Exception as e:                    # try the next public mirror
                last_err = e
        if js is None: raise last_err or RuntimeError("no response")
        seen, res = set(), []
        for el in js.get("elements", []):
            t = el.get("tags", {}); name = t.get("name") or t.get("name:en")
            la = el.get("lat") or (el.get("center") or {}).get("lat"); lo = el.get("lon") or (el.get("center") or {}).get("lon")
            if not name or la is None or (name, round(la, 4)) in seen: continue
            seen.add((name, round(la, 4)))
            addr = ", ".join(v for v in (t.get("addr:housenumber"), t.get("addr:street"), t.get("addr:suburb"),
                                         t.get("addr:city"), t.get("addr:postcode")) if v)
            res.append(dict(name=name, kind=t.get("healthcare") or t.get("amenity") or "clinic",
                            speciality=t.get("healthcare:speciality"), distance_km=round(_km(lat, lon, la, lo), 2),
                            address=addr or None, phone=t.get("phone") or t.get("contact:phone"),
                            website=t.get("website") or t.get("contact:website"), opening_hours=t.get("opening_hours"),
                            lat=la, lon=lo,
                            maps_link=f"https://www.google.com/maps/search/?api=1&query={quote_plus(name)}%20{la},{lo}"))
        res.sort(key=lambda x: x["distance_km"])
        out["results"] = res[:limit]
        if not res:
            out["warnings"].append(dict(code="NONE_FOUND", message=f"No listed gynaecology clinics within {radius_km} km on "
                                                                   "OpenStreetMap. Try a larger radius or the Google Maps link."))
    except Exception as e:
        out.update(status="error", maps_link=out.get("maps_link") or maps_search_link(lat, lon, place))
        out["warnings"].append(dict(code="SERVICE_UNAVAILABLE", message=f"The map service could not be reached ({type(e).__name__}). "
                                                                        "Use the Google Maps link instead."))
    out["note"] = "Listings come from OpenStreetMap and may be incomplete; they are not recommendations."
    return out
