"""
HER360 Menstrual: cycle regularity (FIGO), the single definition every submodule uses.

Source: FIGO ovulatory disorders classification (Munro et al., 2022, doi:10.1093/humrep/deac180),
building on the FIGO 2018 AUB System 1:
  - normal frequency: cycles of 24 to 38 days (frequent < 24, infrequent > 38)
  - irregular: cycle lengths vary (shortest to longest) by MORE than 7 days at ages 18-25 and 42-45,
    or by more than 9 days at ages 26-41

This answers "are her cycles medically regular?". It is deliberately separate from the cycle predictor's
refusal rule (spread over 4 days), which answers "can we predict reliably?". The two can disagree.

PROJECT conventions (to review with a clinician):
  - FIGO gives no threshold under 18; we use the 18-25 value (7 days) and warn that adolescent cycles
    are often irregular in the first years after menarche.
  - Unknown age: the lenient 9-day threshold, so we do not over-flag.
  - At least 3 cycles are needed; at most the 12 most recent (about one year) are judged.
"""
from statistics import median
from typing import List, Optional

MIN_CYCLES = 3
WINDOW = 12
FREQUENT_BELOW, INFREQUENT_ABOVE = 24, 38


def figo_variation_limit(age: Optional[int]) -> int:
    if age is None:
        return 9
    if 26 <= age <= 41:
        return 9
    return 7        # 18-25, 42-45, and (project convention) under 18 / over 45


def assess_regularity(cycle_lengths: List[int], age: Optional[int] = None) -> dict:
    """cycle_lengths: chronological, most recent last. Returns label, flags and the numbers behind them."""
    recent = list(cycle_lengths)[-WINDOW:]
    out = dict(cycle_regularity="insufficient_history", flags=[], cycles_judged=len(recent),
               variation_days=None, variation_limit=figo_variation_limit(age), median_length=None)
    if age is not None and age < 18:
        out["flags"].append("adolescent_norms_unvalidated")
    if age is None:
        out["flags"].append("age_unknown_lenient_threshold")
    if len(recent) < MIN_CYCLES:
        return out

    variation = max(recent) - min(recent)
    mid = median(recent)
    out.update(variation_days=variation, median_length=mid)

    irregular = False
    if variation > out["variation_limit"]:
        out["flags"].append("variation_above_figo")
        irregular = True
    if mid < FREQUENT_BELOW:
        out["flags"].append("frequent")          # typical cycle shorter than 24 days
        irregular = True
    elif mid > INFREQUENT_ABOVE:
        out["flags"].append("infrequent")        # typical cycle longer than 38 days
        irregular = True
    # single out-of-range cycles are reported but do not decide the label on their own
    if any(x < FREQUENT_BELOW for x in recent) and "frequent" not in out["flags"]:
        out["flags"].append("some_cycles_short")
    if any(x > INFREQUENT_ABOVE for x in recent) and "infrequent" not in out["flags"]:
        out["flags"].append("some_cycles_long")

    out["cycle_regularity"] = "irregular" if irregular else "regular"
    return out


def assess_pcos_cycle_pattern(cycle_lengths: List[int], years_since_first_period: Optional[float] = None) -> dict:
    """
    The PCOS-specific definition of irregular cycles, used ONLY to answer the PCOS screen's
    "irregular periods" question. Source: 2023 International Evidence-based PCOS Guideline, rec 1.1.1
    (Teede et al., doi:10.1093/humrep/dead156):
      - first year after the first period: irregular cycles are normal -> not assessable
      - 1 to under 3 years: irregular if cycles < 21 or > 45 days
      - 3 years or more: irregular if cycles < 21 or > 35 days, or fewer than 8 cycles a year
    The typical (median) cycle of the last 12 is judged. Unknown time since first period -> adult rule.
    """
    recent = list(cycle_lengths)[-WINDOW:]
    out = dict(pattern="insufficient_history", rule="adult", median_length=None)
    if years_since_first_period is not None and years_since_first_period < 1:
        out.update(pattern="not_assessable_first_year", rule="first_year")
        return out
    if len(recent) < MIN_CYCLES:
        return out
    mid = median(recent)
    out["median_length"] = mid
    if years_since_first_period is not None and years_since_first_period < 3:
        out["rule"] = "1_to_3_years"
        irregular = mid < 21 or mid > 45
    else:
        irregular = mid < 21 or mid > 35 or (365 / mid) < 8
    out["pattern"] = "irregular" if irregular else "regular"
    return out
