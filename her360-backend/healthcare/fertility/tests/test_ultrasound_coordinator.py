from pathlib import Path
import cv2
import numpy as np

from fertility.ultrasound_coordinator_adapter import UltrasoundCoordinatorAdapter


def test_abstains_on_blurry_image_and_preserves_cycle_payload(tmp_path: Path) -> None:
    blurry_img = tmp_path / "blurry.png"
    cv2.imwrite(str(blurry_img), np.full((224, 224, 3), 127, dtype=np.uint8))

    base_payload = {
        "coordinator_compat": "coordinator-draft-0.1",
        "module": "fertility",
        "cycle_day": 14,
        "ovulation_window_status": "estimated_fertile_window",
    }
    adapter = UltrasoundCoordinatorAdapter(checkpoint_path=None)
    out = adapter.attach_to_coordinator_payload(base_payload, str(blurry_img))

    assert out["cycle_day"] == 14
    assert out["ovulation_window_status"] == "estimated_fertile_window"
    aux = out["auxiliary_outputs"]["ultrasound_visual_context"]
    assert aux["status"] == "abstained"
    assert aux["visual_pattern_hint"] is None
    assert "Non-diagnostic" in aux["disclaimer"]
    assert len(aux["doctor_questions"]) >= 1
