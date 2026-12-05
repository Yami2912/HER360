"""
HER360 PCOS: adaptive question order with guaranteed early stopping (v1)

Idea: ask one symptom question at a time and stop as soon as NO combination of the remaining answers
could change the risk band. Because every symptom weight in the 6-question model is positive, the lowest
possible score is "all remaining answers no" and the highest is "all remaining answers yes". If both give
the same band, the band is already certain: stopping early can never disagree with the full questionnaire.
(This is deterministic curtailment applied to a trained logistic-regression screen.)

Question order: at each step, ask the question most likely to let the screen stop right after it,
using how often each answer is "yes" in the training data (answer_rates in the model file, or given).
"""
import math

SYMPTOMS = ["irregular_cycles", "weight_gain", "excess_hair_growth", "skin_darkening", "pimples"]


def _score(model, values):
    z = 0.0
    for f, v in values.items():
        i = model["features"].index(f)
        if f == "age":
            v = max(v, model["min_age"])
        z += model["coef"][i] * (v - model["mean"][i]) / model["scale"][i]
    return 1 / (1 + math.exp(-(model["intercept"] + z)))


def _band(model, p):
    return "higher" if p >= model["threshold_higher"] else "moderate" if p >= model["threshold_moderate"] else "low"


def bounds(model, age, answers):
    """Lowest and highest possible band given the answers so far (unanswered = None)."""
    i_age = model["features"].index("age")
    age_val = age if age is not None else model["fill_values"][i_age]
    known = {k: int(v) for k, v in answers.items() if v is not None}
    lo = {**{s: known.get(s, 0) for s in SYMPTOMS}, "age": age_val}
    hi = {**{s: known.get(s, 1) for s in SYMPTOMS}, "age": age_val}
    return _band(model, _score(model, lo)), _band(model, _score(model, hi))


def next_question(model, age, answers, answer_rates=None):
    """Returns (question_to_ask or None, band or None). band is set once it is certain.
    answers: {symptom: 1/0 or True/False}; unanswered symptoms are simply left out."""
    answer_rates = answer_rates or model["answer_rates"]
    answers = {k: int(v) for k, v in answers.items() if v is not None}
    b_lo, b_hi = bounds(model, age, answers)
    if b_lo == b_hi:
        return None, b_lo
    remaining = [s for s in SYMPTOMS if answers.get(s) is None]
    best, best_p = None, -1.0
    for q in remaining:
        p_stop = 0.0
        for value, p_value in ((1, answer_rates[q]), (0, 1 - answer_rates[q])):
            lo, hi = bounds(model, age, {**answers, q: value})
            p_stop += p_value * (lo == hi)
        if p_stop > best_p:
            best, best_p = q, p_stop
    return best, None
