"""App-facing PCOS risk function. Reads pcos_model.json written by 07_pcos_final_model.py."""
import json
import math

READABLE = {"age": "your age", "bmi": "your BMI", "irregular_cycles": "irregular periods",
            "weight_gain": "recent weight gain", "excess_hair_growth": "excess hair growth",
            "skin_darkening": "skin darkening", "hair_loss": "hair loss", "pimples": "pimples / acne",
            "fast_food": "frequent fast food", "regular_exercise": "regular exercise"}


def load_model(path="pcos_model.json"):
    return json.load(open(path))


def predict_pcos_risk(answers, model):
    """answers: dict with the 10 feature names; yes/no questions as 1/0, missing ones left out or None."""
    features = model["features"]
    values = []
    for f in features:
        v = answers.get(f)
        v = model["fill_values"][features.index(f)] if v is None else v
        values.append(max(v, model["min_age"]) if f == "age" else v)

    z = [(v - m) / s for v, m, s in zip(values, model["mean"], model["scale"])]
    push = [c * zi for c, zi in zip(model["coef"], z)]
    score = 1 / (1 + math.exp(-(model["intercept"] + sum(push))))

    band = "higher" if score >= model["threshold_higher"] else "moderate" if score >= model["threshold_moderate"] else "low"
    order = sorted(range(len(features)), key=lambda i: -abs(push[i]))
    missing = [f for f in features if answers.get(f) is None]
    answered = [i for i in order if features[i] not in missing]
    def say(i):
        # a yes/no answer of 0 is described as its absence: "no irregular periods", not "irregular periods"
        f = features[i]
        return READABLE[f] if f in ("age", "bmi") or values[i] >= 0.5 else "no " + READABLE[f]

    raising = [say(i) for i in answered if push[i] > 0.1][:3]
    lowering = [say(i) for i in answered if push[i] < -0.1][:2]

    return dict(risk_band=band, score=round(score, 3), main_reasons_raising=raising, main_reasons_lowering=lowering,
                suggest_doctor=band == "higher", unanswered=missing,
                note="This is a screening hint, not a diagnosis.")


if __name__ == "__main__":
    m = load_model()
    example = dict(age=22, bmi=27, irregular_cycles=1, weight_gain=1, excess_hair_growth=1, skin_darkening=0,
                   hair_loss=0, pimples=1, fast_food=0, regular_exercise=0)
    print(predict_pcos_risk(example, m))
    print(predict_pcos_risk(dict(age=18, bmi=21, irregular_cycles=0, regular_exercise=1), m))
