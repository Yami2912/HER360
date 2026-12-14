import math
import os
from typing import Any, Dict, List, Optional
import requests


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate distance in kilometers between two GPS coordinates."""
    earth_radius_km = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = (
        math.sin(dp / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    )
    return round(earth_radius_km * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a)), 2)


class PsychiatristLocatorService:
    GOOGLE_PLACES_URL = "https://places.googleapis.com/v1/places:searchText"
    OSM_OVERPASS_URL = "https://overpass-api.de/api/interpreter"

    def __init__(self, google_api_key: Optional[str] = None, timeout: int = 12):
        self.google_api_key = (
            google_api_key
            if google_api_key is not None
            else os.getenv("GOOGLE_MAPS_API_KEY", "").strip()
        )
        self.timeout = timeout

    def find_nearby(
        self,
        lat: Optional[float] = None,
        lng: Optional[float] = None,
        area_query: Optional[str] = None,
        radius_meters: int = 5000,
        max_results: int = 5,
    ) -> Dict[str, Any]:
        if lat is None and lng is None and not (area_query and area_query.strip()):
            return {
                "status": "missing_location",
                "provider": None,
                "results": [],
                "message": "Provide GPS coordinates (lat, lng) or an area/locality name.",
            }

        if self.google_api_key:
            results = self._search_google_places(
                lat=lat,
                lng=lng,
                area_query=area_query,
                radius_meters=radius_meters,
                max_results=max_results,
            )
            provider = "google_places"
        elif lat is not None and lng is not None:
            results = self._search_osm_overpass(
                lat=lat,
                lng=lng,
                radius_meters=radius_meters,
                max_results=max_results,
            )
            provider = "openstreetmap_overpass"
        else:
            return {
                "status": "configuration_required",
                "provider": None,
                "results": [],
                "message": "Set GOOGLE_MAPS_API_KEY for area text search, or pass (lat, lng) for OpenStreetMap lookup.",
            }

        return {
            "status": "ok" if results else "no_results",
            "provider": provider,
            "count": len(results),
            "results": results,
            "disclaimer": (
                "Directory listings are provided for informational and scheduling support only. "
                "Please call the clinic directly to confirm consultation timings and availability."
            ),
        }

    def _search_google_places(
        self,
        lat: Optional[float],
        lng: Optional[float],
        area_query: Optional[str],
        radius_meters: int,
        max_results: int,
    ) -> List[Dict[str, Any]]:
        headers = {
            "Content-Type": "application/json",
            "X-Goog-Api-Key": self.google_api_key,
            "X-Goog-FieldMask": (
                "places.id,places.displayName,places.formattedAddress,"
                "places.nationalPhoneNumber,places.regularOpeningHours,"
                "places.location,places.googleMapsUri"
            ),
        }
        query_text = (
            f"psychiatrist clinic in {area_query.strip()}"
            if area_query and area_query.strip()
            else "psychiatrist clinic"
        )
        body: Dict[str, Any] = {
            "textQuery": query_text,
            "maxResultCount": max_results,
        }
        if lat is not None and lng is not None:
            body["locationBias"] = {
                "circle": {
                    "center": {"latitude": float(lat), "longitude": float(lng)},
                    "radius": float(radius_meters),
                }
            }

        resp = requests.post(
            self.GOOGLE_PLACES_URL, json=body, headers=headers, timeout=self.timeout
        )
        resp.raise_for_status()
        places = resp.json().get("places", [])

        normalized: List[Dict[str, Any]] = []
        for p in places:
            loc = p.get("location", {})
            p_lat, p_lng = loc.get("latitude"), loc.get("longitude")
            dist_km = (
                haversine_km(lat, lng, p_lat, p_lng)
                if (lat is not None and lng is not None and p_lat is not None and p_lng is not None)
                else None
            )
            weekday_hours = p.get("regularOpeningHours", {}).get("weekdayDescriptions", [])
            normalized.append(
                {
                    "name": p.get("displayName", {}).get("text", "Unnamed Clinic"),
                    "contact": p.get("nationalPhoneNumber") or "Not listed publicly",
                    "timings": weekday_hours if weekday_hours else ["Timings not listed; call to confirm"],
                    "location": {
                        "address": p.get("formattedAddress", "Address unavailable"),
                        "lat": p_lat,
                        "lng": p_lng,
                    },
                    "distance_km": dist_km,
                    "map_url": p.get("googleMapsUri"),
                }
            )

        normalized.sort(
            key=lambda item: (item["distance_km"] is None, item["distance_km"] or 9999.0)
        )
        return normalized[:max_results]

    def _search_osm_overpass(
        self,
        lat: float,
        lng: float,
        radius_meters: int,
        max_results: int,
    ) -> List[Dict[str, Any]]:
        overpass_ql = f"""
        [out:json][timeout:15];
        (
          node["healthcare"="psychiatrist"](around:{radius_meters},{lat},{lng});
          way["healthcare"="psychiatrist"](around:{radius_meters},{lat},{lng});
          node["healthcare:speciality"~"psychiatry",i](around:{radius_meters},{lat},{lng});
          node["amenity"="clinic"]["name"~"psychiatr|mental|mind",i](around:{radius_meters},{lat},{lng});
        );
        out center;
        """
        resp = requests.post(
            self.OSM_OVERPASS_URL, data={"data": overpass_ql}, timeout=self.timeout
        )
        resp.raise_for_status()
        elements = resp.json().get("elements", [])

        normalized: List[Dict[str, Any]] = []
        for el in elements:
            tags = el.get("tags", {})
            p_lat = el.get("lat") or el.get("center", {}).get("lat")
            p_lng = el.get("lon") or el.get("center", {}).get("lon")
            if p_lat is None or p_lng is None:
                continue

            address_parts = [
                tags.get("addr:housenumber"),
                tags.get("addr:street"),
                tags.get("addr:suburb"),
                tags.get("addr:city"),
                tags.get("addr:postcode"),
            ]
            address = ", ".join([part for part in address_parts if part]) or "Address not tagged in OSM"
            opening = tags.get("opening_hours")

            normalized.append(
                {
                    "name": tags.get("name", "Psychiatry Clinic"),
                    "contact": tags.get("phone") or tags.get("contact:phone") or "Not listed publicly",
                    "timings": [opening] if opening else ["Timings not listed; call to confirm"],
                    "location": {
                        "address": address,
                        "lat": p_lat,
                        "lng": p_lng,
                    },
                    "distance_km": haversine_km(lat, lng, p_lat, p_lng),
                    "map_url": f"https://www.openstreetmap.org/?mlat={p_lat}&mlon={p_lng}#map=17/{p_lat}/{p_lng}",
                }
            )

        normalized.sort(key=lambda item: item["distance_km"])
        return normalized[:max_results]
