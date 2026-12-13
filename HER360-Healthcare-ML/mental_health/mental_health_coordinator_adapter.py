from copy import deepcopy
from typing import Any, Dict, Optional

try:
    from .psychiatrist_locator import PsychiatristLocatorService
except ImportError:
    from psychiatrist_locator import PsychiatristLocatorService


CRISIS_SUPPORT_NOTE = (
    "If you are experiencing overwhelming distress or thoughts of self-harm, "
    "please reach out immediately to local emergency services or a 24/7 mental health helpline "
    "(e.g., Tele-MANAS in India: 14416 / 1800-891-4416)."
)


class MentalHealthCoordinatorAdapter:
    COMPAT_VERSION = "coordinator-draft-0.1"

    def __init__(self, locator_service: Optional[PsychiatristLocatorService] = None):
        self.locator_service = locator_service or PsychiatristLocatorService()

    def enrich_payload(
        self,
        coordinator_payload: Dict[str, Any],
        lat: Optional[float] = None,
        lng: Optional[float] = None,
        area_query: Optional[str] = None,
        radius_meters: int = 5000,
        max_results: int = 5,
        high_distress_flag: bool = False,
    ) -> Dict[str, Any]:
        payload = deepcopy(coordinator_payload)
        payload.setdefault("coordinator_compat", self.COMPAT_VERSION)

        aux = payload.setdefault("auxiliary_outputs", {})
        mh_block = aux.setdefault("mental_health", {})

        directory_response = self.locator_service.find_nearby(
            lat=lat,
            lng=lng,
            area_query=area_query,
            radius_meters=radius_meters,
            max_results=max_results,
        )

        mh_block["nearby_psychiatrists"] = directory_response
        mh_block["non_diagnostic_notice"] = (
            "HER360 provides supportive well-being tracking and clinician discovery, "
            "not medical or psychiatric diagnosis."
        )
        if high_distress_flag:
            mh_block["urgent_support"] = CRISIS_SUPPORT_NOTE

        return payload
