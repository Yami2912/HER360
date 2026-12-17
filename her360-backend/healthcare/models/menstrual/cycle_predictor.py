"""
What the HER360 app calls to estimate the next cycle.

    from cycle_predictor import predict_next_cycle
    predict_next_cycle([28, 30, 27, 35, 29], last_period_start="2026-11-01")

It never gives a single date: it gives a range, or says it cannot.
This is an estimate from the user's own log, not medical advice.
"""
import json
import math
import os
from datetime import date, timedelta

import numpy as np

MODEL_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cycle_model.json")


def load_model(path=MODEL_FILE):
    with open(path) as f:
        return json.load(f)


def _refuse(reason):
    return dict(abstain=True, reason=reason, predicted_cycle_length_days=None,
                range_low_days=None, range_high_days=None,
                next_start_low=None, next_start_high=None)


def predict_next_cycle(cycle_lengths, last_period_start=None, model=None):
    model = model or load_model()
    h = np.asarray(cycle_lengths, dtype=float)

    if len(h) < model["min_cycles"]:
        return _refuse(f"We need at least {model['min_cycles']} logged cycles before estimating the next one.")

    # spread is judged on recent cycles only, so one old unusual cycle cannot block predictions for years (E23)
    window = model.get("spread_window")
    recent = h if not window else h[-window:]
    spread = recent.std(ddof=1)
    if spread > model["max_spread"]:
        return _refuse("Your cycle lengths have varied a lot, so we can't give a reliable range. "
                       "Logging a few more cycles helps. If your cycles stay very irregular, "
                       "it is worth talking to a doctor.")

    # recent cycles count slightly more, then pull toward the population average when history is short
    weights = (1 - model["alpha"]) ** np.arange(len(h))[::-1]
    recent_avg = np.sum(weights * h) / np.sum(weights)
    n = len(h)
    point = (n * recent_avg + model["shrink"] * model["population_mean"]) / (n + model["shrink"])

    half_width = model["multiplier"] * max(spread, 0.5 * model["typical_spread"])
    low, high = round(point - half_width), round(point + half_width)

    result = dict(abstain=False, reason=None, predicted_cycle_length_days=round(float(point), 1),
                  range_low_days=low, range_high_days=high, next_start_low=None, next_start_high=None)
    if last_period_start is not None:
        start = date.fromisoformat(str(last_period_start))
        result["next_start_low"] = (start + timedelta(days=low)).isoformat()
        result["next_start_high"] = (start + timedelta(days=high)).isoformat()
    return result


if __name__ == "__main__":
    print(predict_next_cycle([28, 30, 27, 35, 29], last_period_start="2026-11-01"))
    print(predict_next_cycle([28, 30]))
    print(predict_next_cycle([24, 38, 27, 41, 30]))
