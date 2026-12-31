"""
HER360 PCOS ultrasound: scan analysis service (v1).

Input: one ovarian ultrasound image the user uploads (a scan export or a clear photo of it), plus age and
age at first period. Output: the shared envelope used by every HER360 submodule.

Rules
  - Paused states (pregnancy, loss, postpartum, paused) return nothing and give no reason.
  - 2023 International PCOS Guideline (Teede et al. 2023, doi:10.1093/humrep/dead156): there are no definitive criteria
    for polycystic ovarian morphology in adolescents, so ultrasound is not used for PCOS in adolescents (rec 1.4.6);
    full reproductive maturity is taken as 8 years after the first period (rec 1.1.4). Project rule: within 8 years of
    the first period the image is NOT analysed.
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
    if not hasattr(torch.jit, "load"):                      # removed in PyTorch 2.16
        print(f"Ultrasound model not loaded: PyTorch {torch.__version__} is too new. Run: pip install \"torch<2.16\"")
        return None
    model = torch.jit.load(mod_p, map_location="cpu").eval()
    cfg = json.load(open(cfg_p))
    _CACHE[model_dir] = (model, cfg)
    return _CACHE[model_dir]


def describe_reliability(cfg):
    """Plain-words reliability from the config's measured results. A result on a hospital never used in training
    ("unseen ...") comes first, because new users' scans come from clinics the model has never seen."""
    m = cfg.get("metrics", {})
    unseen = [(k, v) for k, v in m.items() if k.startswith("unseen")]
    ext = [(k, v) for k, v in m.items() if k.startswith("external")]

    def _rates(v):
        if "sensitivity" in v and "specificity" in v:
            return (f", catching {round(100 * v['sensitivity'])}% of PCOS scans and correctly clearing "
                    f"{round(100 * v['specificity'])}% of normal scans")
        return ""
    parts = [f"On a hospital never used in training (Borna): AUROC {v['auroc']}{_rates(v)}" for _, v in unseen]
    parts += [f"On new patients of a hospital whose other scans were used in training (Borna): AUROC {v['auroc']}{_rates(v)}"
              for _, v in ext]
    if not parts:
        return "not measured"
    text = ". ".join(parts)
    if cfg.get("reliability_caution"):                       # a known weakness of the test itself is said first
        text = cfg["reliability_caution"] + ". " + text
    if not unseen and "borna" in cfg.get("trained_on", ""):
        text += ". Results for scans from other clinics may be lower"
    return text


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
                               "The 2023 PCOS guideline does not use ovarian ultrasound for PCOS in adolescents, because many follicles are "
                               "normal while the body is still maturing (about 8 years after the first period). "
                               "Your cycle log and symptoms are used instead."))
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
    reliability = describe_reliability(cfg)
    result = dict(
        ultrasound_finding="pcom_pattern_likely" if likely else "pcom_pattern_unlikely",
        suggest_doctor=bool(likely),
        explanation=("The scan shows a pattern often seen in polycystic ovaries (many small follicles). "
                     if likely else "The scan does not show the pattern typical of polycystic ovaries. "
                     "This does not rule out PCOS: the check can miss cases, especially for scans from other machines. ")
                    + "This is a screening aid, not a diagnosis; only a doctor can diagnose PCOS.",
        reliability_on_new_data=reliability,
        model_version=cfg.get("model_version"))
    quality = "limited" if any(w["code"] == "COLOUR_IMAGE" for w in warnings) else "sufficient"
    return _envelope("success", quality, result, warnings, user_id)
