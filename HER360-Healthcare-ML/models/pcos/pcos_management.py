"""
HER360 PCOS: prediction -> management plan (v1)

Turns a PCOS screening result into next steps chosen by the user's risk band and her own top reasons
(the SHAP-style reasons from pcos_service). Rules only, no model: every message cites the guideline
recommendation it comes from, and every message is marked for clinical review before release.

Source: 2023 International Evidence-based Guideline for the Assessment and Management of PCOS
(Teede et al., Human Reproduction 2023, doi:10.1093/humrep/dead156). "rec x.y.z" = its recommendation numbers.

What this never does: diagnose, suggest medicines, or set weight-loss percentages.
"""
GUIDELINE = "2023 International PCOS Guideline (Teede et al., doi:10.1093/humrep/dead156)"
REVIEW = "needs_clinical_review"

# key -> (title, message, source). Wording is a draft for clinical review, kept in one place on purpose.
MESSAGES = {
    "see_doctor_assessment": (
        "Talk to a doctor about PCOS",
        "Your answers show several features linked to PCOS. A doctor can check whether you have it; "
        "this screen cannot diagnose.",
        f"{GUIDELINE}, rec 1.1.1 and 1.3.1"),
    "what_doctor_may_check": (
        "What a doctor may check",
        "If PCOS is diagnosed, the guideline recommends checking blood sugar, cholesterol and blood pressure.",
        f"{GUIDELINE}, rec 1.9.2, 1.8.3, 1.8.4"),
    "mention_hair_growth": (
        "Mention the hair growth",
        "Excess hair growth is one of the clearest signs doctors look for, so mention it at your visit.",
        f"{GUIDELINE}, rec 1.3.1"),
    "mention_cycles": (
        "Keep logging your periods",
        "Irregular periods are a key reason to get checked. A few months of logged periods helps your doctor.",
        f"{GUIDELINE}, rec 1.1.1"),
    "mention_skin_darkening": (
        "Mention the skin darkening",
        "Tell your doctor about darker patches of skin so they can be looked at in person.",
        "Project convention, for clinical review"),
    "acne_context": (
        "About acne",
        "Acne on its own is common and is a weak sign of PCOS; it matters more alongside other signs.",
        f"{GUIDELINE}, rec 1.3.2"),
    "activity_adult": (
        "Move regularly",
        "Aim for 150 to 300 minutes of moderate activity (or 75 to 150 minutes of vigorous activity) a week, "
        "plus muscle-strengthening on 2 non-consecutive days.",
        f"{GUIDELINE}, rec 3.4.3"),
    "activity_adult_weight": (
        "Move regularly",
        "To help manage weight, the guideline suggests about 250 minutes of moderate (or 150 minutes of vigorous) "
        "activity a week, plus muscle-strengthening on 2 non-consecutive days.",
        f"{GUIDELINE}, rec 3.4 (weight management)"),
    "activity_teen": (
        "Move every day",
        "Aim for at least 60 minutes of moderate to vigorous activity a day, with muscle- and bone-strengthening "
        "activity at least 3 times a week.",
        f"{GUIDELINE}, rec 3.4 (adolescents)"),
    "less_sitting": (
        "Sit less",
        "Swapping sitting or screen time for any movement, even light, has health benefits.",
        f"{GUIDELINE}, rec 3.4"),
    "healthy_eating": (
        "Eat in a way you can keep up",
        "No special PCOS diet is better than another. Healthy eating that suits your tastes and routine is what helps.",
        f"{GUIDELINE}, rec 3.3.1 and 3.3.2"),
    "weight_respect": (
        "Your weight is not the whole story",
        "PCOS affects people of every size. You can ask a doctor not to be weighed, or to be weighed without seeing the number.",
        f"{GUIDELINE}, rec 3.6.1 and 3.6.4"),
    "mood_checkin": (
        "Check in on how you feel",
        "Low mood and anxiety are more common with PCOS. A short wellbeing check-in can help you notice changes.",
        f"{GUIDELINE}, rec 2.2.1 and 2.2.2"),
    "teen_context": (
        "For younger users",
        "Periods are often irregular in the first years after they start, and doctors assess PCOS differently in teens. "
        "Some teens are checked again later rather than diagnosed early.",
        f"{GUIDELINE}, rec 1.1.1 and 1.1.4"),
    "moderate_keep_tracking": (
        "Nothing urgent",
        "Some features are present, which is common. Keep tracking and take this screen again in about 6 months, "
        "or sooner if things change.",
        "Project convention, for clinical review"),
}

REASON_TO_MESSAGE = {
    "excess hair growth": "mention_hair_growth",
    "irregular periods": "mention_cycles",
    "skin darkening": "mention_skin_darkening",
    "pimples / acne": "acne_context",
}


def _item(key, priority):
    title, message, source = MESSAGES[key]
    return dict(key=key, title=title, message=message, source=source, priority=priority, review_status=REVIEW)


def build_plan(pcos_envelope, age=None):
    """pcos_envelope: what pcos_service.screen_pcos() returned. Returns the plan, most important first."""
    status = pcos_envelope["status"]
    if status != "success":
        return dict(status="no_plan", reason=status, items=[])
    r = pcos_envelope["result"]
    band, reasons = r["risk_band"], r["main_reasons_raising"]
    teen = age is not None and age < 18
    keys = {}

    def add(key, priority):
        keys[key] = min(priority, keys.get(key, priority))

    if band == "higher":
        add("see_doctor_assessment", 1)
        add("what_doctor_may_check", 4)
        add("mood_checkin", 3)
    elif band == "moderate":
        add("moderate_keep_tracking", 1)

    for reason in reasons:
        if reason in REASON_TO_MESSAGE:
            add(REASON_TO_MESSAGE[reason], 2)

    weight = "recent weight gain" in reasons
    if teen:
        add("activity_teen", 3)
        add("teen_context", 2)
    else:
        add("activity_adult_weight" if weight else "activity_adult", 3)
    add("healthy_eating", 3)
    add("less_sitting", 5)
    if weight:
        add("weight_respect", 4)

    items = sorted((_item(k, p) for k, p in keys.items()), key=lambda i: (i["priority"], i["key"]))
    return dict(status="plan", risk_band=band, items=items)
