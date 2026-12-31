import json, pathlib
import numpy as np
from conftest import ROOT, scan_bytes
from us_preprocess import load_gray_bytes, prep_ours
from us_service import analyse_scan


def test_paused_states_return_nothing(model_dir):
    for s in ("active_pregnancy", "loss_confirmed", "postpartum", "paused"):
        out = analyse_scan(scan_bytes(), "u", age=30, reproductive_state=s, model_dir=model_dir)
        assert out["status"] == "paused" and out["result"] == {} and out["warnings"] == []


def test_guideline_8_year_rule_blocks_analysis(model_dir):
    out = analyse_scan(scan_bytes(), "u", age=19, age_at_first_period=12, model_dir=model_dir)
    assert out["status"] == "insufficient_data" and out["result"]["ultrasound_finding"] == "not_assessed"
    assert any(w["code"] == "ULTRASOUND_NOT_USED_WITHIN_8_YEARS" for w in out["warnings"])
    ok = analyse_scan(scan_bytes(), "u", age=21, age_at_first_period=12, model_dir=model_dir)
    assert ok["status"] == "success"


def test_missing_first_period_age_is_assumed_and_said(model_dir):
    out = analyse_scan(scan_bytes(), "u", age=30, model_dir=model_dir)
    assert any(w["code"] == "AGE_AT_FIRST_PERIOD_ASSUMED" for w in out["warnings"])


def test_bad_and_small_images(model_dir):
    assert analyse_scan(b"not an image", "u", age=30, model_dir=model_dir)["status"] == "error"
    small = analyse_scan(scan_bytes(size=(100, 90)), "u", age=30, model_dir=model_dir)
    assert small["status"] == "insufficient_data" and small["warnings"][-1]["code"] == "IMAGE_TOO_SMALL"


def test_missing_model_is_an_error_not_a_crash(tmp_path):
    out = analyse_scan(scan_bytes(), "u", age=30, model_dir=str(tmp_path))
    assert out["status"] == "error" and out["warnings"][-1]["code"] == "MODEL_NOT_AVAILABLE"


def test_result_is_a_pattern_word_never_a_probability(model_dir):
    many = analyse_scan(scan_bytes(follicles=25), "u", age=30, age_at_first_period=12, model_dir=model_dir)
    few = analyse_scan(scan_bytes(follicles=0), "u", age=30, age_at_first_period=12, model_dir=model_dir)
    assert many["result"]["ultrasound_finding"] == "pcom_pattern_likely" and many["result"]["suggest_doctor"]
    assert few["result"]["ultrasound_finding"] == "pcom_pattern_unlikely" and not few["result"]["suggest_doctor"]
    for out in (many, few):
        assert not any(isinstance(v, float) for v in out["result"].values())
        assert "not a diagnosis" in out["result"]["explanation"]
        assert "external" not in out["result"]["reliability_on_new_data"] and "borna" in out["result"]["reliability_on_new_data"].lower()


def test_colour_photo_is_flagged(model_dir):
    out = analyse_scan(scan_bytes(colour=True), "u", age=30, age_at_first_period=12, model_dir=model_dir)
    assert any(w["code"] == "COLOUR_IMAGE" for w in out["warnings"]) and out["data_quality"] == "limited"


def test_app_preprocessing_is_identical_to_the_training_notebook():
    nb = json.loads((ROOT / "notebooks" / "pcos_ultrasound" / "HER360_PCOS_Ultrasound_Research.ipynb").read_text())
    src = next("".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code" and "def prep_ours" in "".join(c["source"]))
    start = src.index("def prep_ours"); end = src.index("\nCACHE", start)
    import cv2
    ns = dict(np=np, cv2=cv2, IMG=96)
    exec(src[start:end], ns)
    g = load_gray_bytes(scan_bytes(follicles=12))
    assert np.array_equal(ns["prep_ours"](g), prep_ours(g, 96))


def test_unseen_hospital_result_is_shown_first():
    from us_service import describe_reliability
    cfg = {"trained_on": "pcosgen+borna", "metrics": {
        "external: borna (5-part cross-fitted estimate)": dict(auroc=0.93, sensitivity=0.9, specificity=0.8),
        "unseen hospital: borna, never in training (v6, 5 seeds)": dict(auroc=0.864, sensitivity=0.669, specificity=0.821),
        "internal test": dict(auroc=0.95, n=37)}}
    text = describe_reliability(cfg)
    assert text.startswith("On a hospital never used in training (Borna): AUROC 0.864")
    assert "catching 67% of PCOS scans" in text and "0.93" in text and "0.95" not in text
    assert describe_reliability({"metrics": {}}) == "not measured"


def test_known_weakness_of_the_test_data_is_said_first():
    from us_service import DEFAULT_DIR, describe_reliability
    cfg = json.loads((pathlib.Path(DEFAULT_DIR) / "pcos_us_config.json").read_text(encoding="utf-8"))
    assert describe_reliability(cfg).startswith("Early research result")


def test_too_new_pytorch_is_reported_not_a_crash(model_dir, monkeypatch, capsys):
    import torch, us_service
    monkeypatch.delattr(torch.jit, "load")
    monkeypatch.setattr(us_service, "_CACHE", {})
    assert us_service.load_model(model_dir) is None
    assert "torch<2.16" in capsys.readouterr().out
