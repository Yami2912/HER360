"""Mental Health psychiatrist finder through the gateway.

Yami's PsychiatristLocatorService (healthcare/mental_health/psychiatrist_locator.py) had no route, so the app could
not reach it. This file only calls it; her file is unchanged.

GET /mental-health/me/psychiatrists/nearby?lat=..&lng=..   or   ?place=Andheri, Mumbai
  - login required (the /mental-health prefix is protected in gateway/main.py)
  - with a typed place and no GOOGLE_MAPS_API_KEY, her service cannot search (it needs coordinates for its
    OpenStreetMap fallback), so the place is first turned into coordinates with the geocoder of the PCOS
    gynaecologist finder (gynae_finder.geocode, OpenStreetMap Nominatim)
  - if the map service cannot be reached: 200 with status "service_unavailable" and the backup link, not a crash
  - every answer carries a Google Maps search link as a backup and the India helplines that her Mental Health
    support plan already uses (INDIA_SUPPORT_RESOURCES), because someone looking for a psychiatrist may need help now
"""
import os
from typing import Optional
from urllib.parse import quote_plus

import requests
from fastapi import APIRouter, Query

from gateway import config
from gateway.services import load_by_path
from app.services.mental_health.mental_health_support import INDIA_SUPPORT_RESOURCES  # Yami's helplines

_locator = load_by_path("psychiatrist_locator_her360",
                        config.HEALTHCARE / "mental_health" / "psychiatrist_locator.py")

router = APIRouter(prefix="/mental-health/me", tags=["mental-health: psychiatrist finder"])


UA = {"User-Agent": "HER360-student-project/1.0 (healthcare demo)"}


def geocode(place, timeout=10):
    """Typed place -> (lat, lng, label) with OpenStreetMap Nominatim, only for Yami's OSM fallback (no Google key)."""
    r = requests.get("https://nominatim.openstreetmap.org/search", headers=UA, timeout=timeout,
                     params=dict(q=place, format="json", limit=1, countrycodes="in"))
    r.raise_for_status(); js = r.json()
    if not js:
        return None
    return float(js[0]["lat"]), float(js[0]["lon"]), js[0].get("display_name")


def _embed(lat=None, lng=None, place=None):
    q = f"psychiatrist near {lat:.5f},{lng:.5f}" if lat is not None and lng is not None else f"psychiatrist near {place or 'me'}"
    return f"https://maps.google.com/maps?q={quote_plus(q)}&z=13&output=embed"


def _backup_link(lat=None, lng=None, place=None):
    if lat is not None and lng is not None:
        return f"https://www.google.com/maps/search/psychiatrist/@{lat},{lng},14z"
    return "https://www.google.com/maps/search/" + quote_plus(f"psychiatrist near {place}" if place else "psychiatrist near me")


@router.get("/psychiatrists/nearby")
def psychiatrists_nearby(lat: Optional[float] = Query(None, ge=-90, le=90),
                         lng: Optional[float] = Query(None, ge=-180, le=180),
                         place: Optional[str] = Query(None, max_length=120),
                         radius_km: float = Query(5, gt=0, le=25),
                         limit: int = Query(5, ge=1, le=10)):
    place = (place or "").strip() or None
    service = _locator.PsychiatristLocatorService()
    location_source = "coordinates" if (lat is not None and lng is not None) else None
    resolved_place = None
    try:
        if location_source is None and place and not service.google_api_key:
            found = geocode(place)
            if found:
                lat, lng, resolved_place = found
                location_source = "place_geocoded"
        elif location_source is None and place:
            location_source = "place_text_google"
        out = service.find_nearby(lat=lat, lng=lng, area_query=place,
                                  radius_meters=int(radius_km * 1000), max_results=limit)
    except requests.RequestException:
        out = {"status": "service_unavailable", "provider": None, "results": [],
               "message": "The map service could not be reached. Use the Google Maps link below, or try again later."}
    out.update(location_source=location_source, resolved_place=resolved_place,
               backup_search_link=_backup_link(lat, lng, place),
               map_embed_url=_embed(lat, lng, place),
               helplines=INDIA_SUPPORT_RESOURCES,
               note="Listings are not recommendations. If you are in danger or thinking of harming yourself, "
                    "call 112 or Tele-MANAS 14416 now.")
    if place and location_source is None and out.get("status") in ("configuration_required", "missing_location"):
        out["message"] = "That place could not be found. Try a city or area name, or share your location."
    return out
