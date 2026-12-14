from copy import deepcopy
from typing import Any, Dict, Optional

try:
    from .psychiatrist_locator import PsychiatristLocatorService
except ImportError:
    from psychiatrist_locator import PsychiatristLocatorService


CRISIS_SUPPORT_MESSAGE = (
    "If you are in severe distress or having thoughts of self-harm, please contact "
    "local emergency services or a 24/7 helpline immediately (for example, "
    "Tele-MANAS in India: 14416 or 1800-891-4416)."
)


class MentalHealthCoordinatorAdapter:
    CONTRACT_VERSION = "coordinator-draft-0.1"

    def __init__(self, locator_service: Optional[PsychiatristLocatorService] = None):
        self.locator_service = locator_service or PsychiatristLocatorService()

    def attach_nearby_psychiatrists(
        self,
        coordinator_payload: Dict[str, Any],
        lat: Optional[float] = None,
        lng: Optional[float] = None,
        area_query: Optional[str] = None,
        radius_meters: int = 5000,
        max_results: int = 5,
        high_distress: bool = False,
    ) -> Dict[str, Any]:
        updated = deepcopy(coordinator_payload)
        updated.setdefault("coordinator_compat", self.CONTRACT_VERSION)

        aux = updated.setdefault("auxiliary_outputs", {})
        mh_section = aux.setdefault("mental_health", {})

        mh_section["nearby_psychiatrists"] = self.locator_service.find_nearby(
            lat=lat,
            lng=lng,
            area_query=area_query,
            radius_meters=radius_meters,
            max_results=max_results,
        )
        mh_section["non_diagnostic_disclaimer"] = (
            "This feature helps locate mental health professionals for support and "
            "scheduling; it does not provide clinical diagnosis."
        )
        if high_distress:
            mh_section["crisis_support"] = CRISIS_SUPPORT_MESSAGE

        return updated
