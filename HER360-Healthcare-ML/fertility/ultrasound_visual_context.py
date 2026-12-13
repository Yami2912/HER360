from pathlib import Path
from typing import Any, Dict, List, Tuple

import cv2
import numpy as np
from PIL import Image, ImageFile
import torch
import torch.nn as nn
import torch.nn.functional as F
from torchvision import models, transforms

ImageFile.LOAD_TRUNCATED_IMAGES = True

DEFAULT_CLASSES: List[str] = [
    "complex_cyst",
    "dominant_follicle",
    "healthy",
    "poly_cyst",
    "simple_cyst",
]

DOCTOR_QUESTIONS: Dict[str, List[str]] = {
    "dominant_follicle": [
        "How does this scan's follicular appearance align with where I am in my current cycle?",
        "Do I need follow-up monitoring or cycle tracking to understand ovulation timing?",
    ],
    "poly_cyst": [
        "Could you explain what features on this scan relate to polycystic ovarian patterns and my symptoms?",
        "What hormone or cycle evaluations make sense for me to discuss next?",
    ],
    "healthy": [
        "Does this visual appearance match what you'd expect for my stage of evaluation?",
        "What baseline tracking or next steps do you recommend for my fertility goals?",
    ],
    "simple_cyst": [
        "Is a simple cyst pattern typically something we simply re-check later, or does it warrant follow-up?",
        "Should any symptoms I have change how we monitor this?",
    ],
    "complex_cyst": [
        "What follow-up imaging or specialist review should we consider for a complex cyst appearance?",
        "Are there specific symptoms I should watch for before our next visit?",
    ],
}

NON_DIAGNOSTIC_DISCLAIMER = (
    "Non-diagnostic exploratory visual aid only. This does not diagnose, rule out, "
    "or confirm any medical condition or ovulation status."
)

_VAL_TF = transforms.Compose([
    transforms.Resize((224, 224)),
    transforms.ToTensor(),
    transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
])


def assess_image_quality(image_path: str) -> Tuple[bool, str]:
    gray = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)
    if gray is None:
        return False, "unreadable_image"
    blur_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    contrast_std = float(gray.std())
    if blur_var < 25.0:
        return False, f"low_sharpness_blur_var={blur_var:.1f}"
    if contrast_std < 18.0:
        return False, f"low_contrast_std={contrast_std:.1f}"
    return True, f"ok(blur_var={blur_var:.1f},contrast_std={contrast_std:.1f})"


class UltrasoundVisualContextService:
    """Non-diagnostic exploratory ultrasound context & question-prep helper for coordinator-draft-0.1."""

    def __init__(self, checkpoint_path: str, conf_threshold: float = 0.65, device: str | None = None):
        ckpt_file = Path(checkpoint_path)
        if not ckpt_file.exists():
            raise FileNotFoundError(f"Checkpoint not found: {ckpt_file}")

        self.conf_threshold = float(conf_threshold)
        self.device = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))

        ckpt = torch.load(ckpt_file, map_location=self.device)
        self.classes: List[str] = list(ckpt.get("classes", DEFAULT_CLASSES))

        model = models.resnet18(weights=None)
        model.fc = nn.Linear(model.fc.in_features, len(self.classes))
        model.load_state_dict(ckpt["state_dict"])
        self.model = model.to(self.device).eval()

    def analyze(self, image_path: str) -> Dict[str, Any]:
        quality_ok, quality_reason = assess_image_quality(image_path)
        if not quality_ok:
            return {
                "module": "fertility",
                "auxiliary_service": "ultrasound_visual_context",
                "coordinator_compat": "coordinator-draft-0.1",
                "status": "abstained",
                "reason": quality_reason,
                "visual_pattern_hint": None,
                "confidence": None,
                "doctor_questions": [
                    "Can you walk me through what this ultrasound image shows in plain language?",
                    "What does this scan mean in the context of my cycle and fertility questions?",
                ],
                "disclaimer": NON_DIAGNOSTIC_DISCLAIMER,
            }

        img = Image.open(image_path).convert("RGB")
        x = _VAL_TF(img).unsqueeze(0).to(self.device)
        with torch.no_grad():
            probs = F.softmax(self.model(x), dim=1).squeeze(0).cpu().numpy()

        top_idx = int(np.argmax(probs))
        top_conf = float(probs[top_idx])
        top_label = self.classes[top_idx]

        if top_conf < self.conf_threshold:
            return {
                "module": "fertility",
                "auxiliary_service": "ultrasound_visual_context",
                "coordinator_compat": "coordinator-draft-0.1",
                "status": "abstained",
                "reason": f"low_confidence({top_conf:.2f}<{self.conf_threshold:.2f})",
                "visual_pattern_hint": None,
                "confidence": round(top_conf, 4),
                "doctor_questions": [
                    "The image pattern wasn't clear enough for an automated summary—could you explain the key takeaways from this scan?",
                    "How should we interpret this alongside my cycle history?",
                ],
                "disclaimer": NON_DIAGNOSTIC_DISCLAIMER,
            }

        return {
            "module": "fertility",
            "auxiliary_service": "ultrasound_visual_context",
            "coordinator_compat": "coordinator-draft-0.1",
            "status": "exploratory_context",
            "reason": quality_reason,
            "visual_pattern_hint": top_label,
            "confidence": round(top_conf, 4),
            "doctor_questions": DOCTOR_QUESTIONS.get(top_label, []),
            "disclaimer": NON_DIAGNOSTIC_DISCLAIMER,
        }
