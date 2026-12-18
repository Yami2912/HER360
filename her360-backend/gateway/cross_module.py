"""What Healthcare, Finance and Career tell each other. Coarse signals only: no diagnoses, no reasons, no amounts.

Healthcare -> Career   stress_level (low/high) and recovery_mode (yes/no)     -> Career's CrossModuleContext
Finance    -> Career   monthly_upskilling_budget_inr from Finance's budget band -> Career's CrossModuleContext
Career     -> Finance  upskilling / free track / maternity planning flags      -> Finance's Coordinator result
Safety     -> Career   support_mode (yes/no) after a recent SOS or alert         -> Career's recovery_mode (lighter pace)

Each module's OWN adapter functions do the work (career_coordinator_adapter.from_healthcare,
finance_coordinator_adapter.to_career_inputs / from_career). This file only connects them and translates two values
whose formats differ between the teams' contracts (see the comments marked TRANSLATION).
"""
from gateway import links
from gateway.services import career_adapter, finance_adapter
from safety.backend import safety_api
from safety.integration import safety_coordinator_adapter as safety_adapter

# TRANSLATION 1: Career's from_healthcare() answers "high" or "normal", but Career's own CrossModuleContext accepts only
# "low", "moderate" or "high". "normal" is passed on as "low" so Career does not reject it.
STRESS_FOR_CAREER = {"high": "high", "normal": "low"}

# TRANSLATION 2: Finance gives a budget BAND, Career wants a monthly amount in rupees. The band's upper limit is used
# (Career only checks whether it is under Rs 1,500, its "free courses first" threshold).
BAND_TO_MONTHLY_INR = {"0_to_500_inr": 500, "501_to_2000_inr": 2000, "2001_to_10000_inr": 10000, "above_10000_inr": 20000}

RECOVERY_STATES = {"postpartum", "loss_confirmed"}


def healthcare_results(uid):
    from gateway.healthcare_bridge import coordinator_payload
    return coordinator_payload(uid)["results"]


def career_context(uid):
    """Everything Career may know from the other modules, for its recommendations (pace and free/paid track)."""
    from gateway.healthcare_bridge import _sync_age
    hc_user = _sync_age(uid)
    hc = career_adapter.from_healthcare(healthcare_results(uid))
    ctx = {"stress_level": STRESS_FOR_CAREER.get(hc.get("stress_level"), "low"),
           "recovery_mode": (hc_user.get("reproductive_state") or "") in RECOVERY_STATES,   # yes/no only, never why
           "monthly_upskilling_budget_inr": None,
           "financial_runway_months": None}                                                 # Finance gives no runway yet
    fin = links.get_output(uid, "finance_coordinator")
    if fin:
        f = finance_adapter.to_career_inputs(fin)
        if f.get("budget_constrained"):
            ctx["monthly_upskilling_budget_inr"] = 0
        elif f.get("upskilling_budget_band_inr") in BAND_TO_MONTHLY_INR:
            ctx["monthly_upskilling_budget_inr"] = BAND_TO_MONTHLY_INR[f["upskilling_budget_band_inr"]]
    # Safety's own adapter decides what Career may see: after a recent SOS or alert (support_mode), Career lightens the
    # roadmap the same way it does for recovery. Only yes/no reaches Career: never what happened, where or when.
    if safety_adapter.to_career_inputs(safety_api.context(uid)).get("safety_support_mode"):
        ctx["recovery_mode"] = True
    return ctx


def career_coordinator(uid):
    """Career's Coordinator result from its latest recommendations, rights answer and interview analysis."""
    a = links.get_output(uid, "career_recommend")
    b = links.get_output(uid, "career_rights")
    c = links.get_output(uid, "career_video")
    if not (a or b or c):
        return None
    out = career_adapter.to_coordinator_format(feature_a_result=a, feature_b_result=b, feature_c_result=c)
    links.save_output(uid, "career_coordinator", out)
    return out
