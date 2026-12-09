"""
HER360 PCOS ultrasound: scan analysis service (v1).

Input: one ovarian ultrasound image the user uploads (a scan export or a clear photo of it), plus age and
age at first period. Output: the shared envelope used by every HER360 submodule.

Rules
  - Paused states (pregnancy, loss, postpartum, paused) return nothing and give no reason.
  - 2023 International PCOS Guideline: pelvic ultrasound is not recommended for PCOS diagnosis within 8 years of
    the first period (Teede et al. 2023, doi:10.1093/humrep/dead156). Within that window the image is NOT analysed.
    If age at first period is missing, 12 is assumed and a warning says so.
  - The model's probability is never returned. The result is a pattern word (likely / unlikely polycystic ovarian
    morphology), the reliability measured on external data, and a doctor prompt.
  - This is screening support, not diagnosis.
"""
import json
import os
from datetime import datetime, timezone

import numpy as np

from us_preprocess import colour_level, load_gray_bytes, prep_ours, to_tensor_array

PAUSED = {"active_pregnancy", "loss_confirmed", "postpartum", "paused"}
DEFAULT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "deploy")
ASSUMED_AGE_AT_FIRST_PERIOD = 12
MIN_YEARS_SINCE_FIRST_PERIOD = 8
MIN_SIDE = 128
_CACHE = {}


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _envelope(status, quality, result=None, warnings=None, user_id=None):
    return dict(user_id=user_id, feature="pcos_ultrasound", status=status, data_quality=quality,
                result=result or {}, warnings=warnings or [], generated_at=_now(), version="v1")


def _w(code, message):
    return dict(code=code, message=message)


def load_model(model_dir=None):
    model_dir = model_dir or os.environ.get("HER360_US_MODEL_DIR", DEFAULT_DIR)
    if model_dir in _CACHE:
        return _CACHE[model_dir]
    cfg_p, mod_p = os.path.join(model_dir, "pcos_us_config.json"), os.path.join(model_dir, "pcos_us_model.pt")
    if not (os.path.exists(cfg_p) and os.path.exists(mod_p)):
        return None
    import torch
    model = torch.jit.load(mod_p, map_location="cpu").eval()
    cfg = json.load(open(cfg_p))
    _CACHE[model_dir] = (model, cfg)
    return _CACHE[model_dir]


def analyse_scan(image_bytes, user_id, age=None, age_at_first_period=None,
                 reproductive_state="cycle_tracking", model_dir=None):
    if reproductive_state in PAUSED:
        return _envelope("paused", "not_applicable", user_id=user_id)
    warnings = []

    # guideline age gate
    if age is not None:
        first = age_at_first_period
        if first is None:
            first = ASSUMED_AGE_AT_FIRST_PERIOD
            warnings.append(_w("AGE_AT_FIRST_PERIOD_ASSUMED",
                               "Age at first period not given; 12 was assumed for the 8-year ultrasound rule."))
        if age - first < MIN_YEARS_SINCE_FIRST_PERIOD:
            warnings.append(_w("ULTRASOUND_NOT_USED_WITHIN_8_YEARS",
                               "Guidelines do not use ovarian ultrasound for PCOS within 8 years of the first period, "
                               "because many follicles are normal at this age. Your cycle log and symptoms are used instead."))
            return _envelope("insufficient_data", "not_applicable", dict(ultrasound_finding="not_assessed"),
                             warnings, user_id)
    else:
        warnings.append(_w("AGE_MISSING", "Age not given, so the 8-year ultrasound rule could not be checked."))

    try:
        g = load_gray_bytes(image_bytes)
    except Exception:
        return _envelope("error", "insufficient", dict(ultrasound_finding="not_assessed"),
                         warnings + [_w("INVALID_IMAGE", "The file could not be read as an image.")], user_id)
    if min(g.shape) < MIN_SIDE:
        return _envelope("insufficient_data", "insufficient", dict(ultrasound_finding="not_assessed"),
                         warnings + [_w("IMAGE_TOO_SMALL", f"The image is smaller than {MIN_SIDE} pixels on one side.")],
                         user_id)
    if colour_level(image_bytes) > 12:
        warnings.append(_w("COLOUR_IMAGE", "This looks like a colour photo rather than a scan export; "
                                           "results are less reliable for photos of screens or printouts."))

    loaded = load_model(model_dir)
    if loaded is None:
        return _envelope("error", "not_applicable", dict(ultrasound_finding="not_assessed"),
                         warnings + [_w("MODEL_NOT_AVAILABLE", "The ultrasound model is not installed on this server.")],
                         user_id)
    model, cfg = loaded
    import torch
    x = torch.from_numpy(to_tensor_array(prep_ours(g, cfg["img_size"])))
    with torch.no_grad():
        p = float(torch.sigmoid(model(x)).reshape(-1)[0])
    likely = p >= cfg["threshold_higher"]
    ext = {k: v for k, v in cfg.get("metrics", {}).items() if k.startswith("external")}
    reliability = ", ".join(f"AUROC {v['auroc']} on {k.split(': ')[1]}" for k, v in ext.items()) or "not measured"
    result = dict(
        ultrasound_finding="pcom_pattern_likely" if likely else "pcom_pattern_unlikely",
        suggest_doctor=bool(likely),
        explanation=("The scan shows a pattern often seen in polycystic ovaries (many small follicles). "
                     if likely else "The scan does not show the pattern typical of polycystic ovaries. ")
                    + "This is a screening aid, not a diagnosis; only a doctor can diagnose PCOS.",
        reliability_on_new_data=reliability,
        model_version=cfg.get("model_version"))
    quality = "limited" if any(w["code"] == "COLOUR_IMAGE" for w in warnings) else "sufficient"
    return _envelope("success", quality, result, warnings, user_id)
