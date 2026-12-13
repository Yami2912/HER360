from typing import Any, Dict, Optional

from fertility.ultrasound_visual_context import UltrasoundVisualContextService


class UltrasoundCoordinatorAdapter:
    """Connects UltrasoundVisualContextService into coordinator-draft-0.1."""

    def __init__(
        self,
        checkpoint_path: Optional[str] = None,
        conf_threshold: float = 0.65,
        service: Optional[UltrasoundVisualContextService] = None,
    ) -> None:
        if service is not None:
            self.service = service
        elif checkpoint_path:
            self.service = UltrasoundVisualContextService(
                checkpoint_path=checkpoint_path,
                conf_threshold=conf_threshold,
            )
        else:
            self.service = None

    def attach_to_coordinator_payload(
        self,
        coordinator_payload: Dict[str, Any],
        ultrasound_image_path: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Attach non-diagnostic ultrasound context without altering core cycle output."""
        enriched = dict(coordinator_payload)
        enriched.setdefault("coordinator_compat", "coordinator-draft-0.1")
        enriched.setdefault("auxiliary_outputs", {})

        if not ultrasound_image_path:
            return enriched

        if self.service is None:
            enriched["auxiliary_outputs"]["ultrasound_visual_context"] = {
                "module": "fertility",
                "auxiliary_service": "ultrasound_visual_context",
                "coordinator_compat": "coordinator-draft-0.1",
                "status": "abstained",
                "reason": "checkpoint_not_configured",
                "visual_pattern_hint": None,
                "confidence": None,
                "doctor_questions": [
                    "Can you review my ultrasound scan directly and explain how it fits my cycle?",
                ],
                "disclaimer": (
                    "Non-diagnostic exploratory visual aid only. This does not diagnose, "
                    "rule out, or confirm any medical condition or ovulation status."
                ),
            }
            return enriched

        enriched["auxiliary_outputs"]["ultrasound_visual_context"] = self.service.analyze(
            ultrasound_image_path
        )
        return enriched
