"""
HER360 Menstrual: guidance, and exercise/yoga suggestions by age group (v1)

Rules only, no model. Reads the Menstrual envelope (menstrual_service.analyse_cycles) plus optional
symptom information, and returns messages, most important first. Every message cites its source and is
marked for clinical review before release.

Sources
  WHO_PA   : WHO 2020 guidelines on physical activity and sedentary behaviour (Bull et al., BJSM 2020,
             doi:10.1136/bjsports-2020-102955)
  COCHRANE : Armour et al., Exercise for dysmenorrhoea, Cochrane 2019 (doi:10.1002/14651858.CD004142.pub4).
             Low to very low quality evidence; studies used yoga, stretching, core work, aerobics or Zumba,
             mostly 3 times a week for 45-60 minutes, through the month.
  FIGO     : Munro et al. 2022 (doi:10.1093/humrep/deac180)

Age groups: the evidence separates adolescents (under 18) from adults (18+). It does NOT separate the
project's 16-25 and 26-40 groups, so those get the same adult advice.
"""
WHO_PA = "WHO 2020 physical activity guidelines (doi:10.1136/bjsports-2020-102955)"
COCHRANE = "Cochrane review, Exercise for dysmenorrhoea, 2019 (doi:10.1002/14651858.CD004142.pub4)"
FIGO = "FIGO, Munro et al. 2022 (doi:10.1093/humrep/deac180)"
CONVENTION = "Project convention, for clinical review"
REVIEW = "needs_clinical_review"

MESSAGES = {
    # activity by age group
    "activity_teen": ("Move every day",
                      "Aim for an average of 60 minutes a day of moderate to vigorous activity, mostly aerobic, "
                      "and include muscle-strengthening activities.", WHO_PA),
    "activity_adult": ("Move regularly",
                       "Aim for 150 to 300 minutes of moderate activity, or 75 to 150 minutes of vigorous activity, "
                       "each week, plus muscle-strengthening activities.", WHO_PA),
    "less_sitting": ("Sit less", "Cutting down sitting and screen time helps at every age.", WHO_PA),
    # exercise and yoga for period pain
    "exercise_for_period_pain": ("Exercise may ease period pain",
                                 "Regular exercise through the month, gentle (yoga, stretching) or energetic "
                                 "(aerobics, dance), may reduce period pain. Studies mostly used about 45 to 60 "
                                 "minutes, 3 times a week. The evidence is still limited.", COCHRANE),
    "gentle_options": ("Gentle options",
                       "If you prefer gentle movement, yoga, stretching and core exercises were the gentle "
                       "options studied.", COCHRANE),
    "severe_pain_doctor": ("Severe pain is worth checking",
                           "Period pain that stops you doing daily things, or gets worse over time, is worth "
                           "talking to a doctor about.", CONVENTION),
    # cycle guidance
    "irregular_explained": ("About your cycles",
                            "Your cycle lengths vary more than usual. This can happen for many reasons, such as "
                            "stress, illness or travel. If it keeps happening over several months, talk to a doctor.",
                            FIGO),
    "frequent_explained": ("Short cycles",
                           "Your cycles are usually shorter than 24 days. If this continues, mention it to a doctor.", FIGO),
    "infrequent_explained": ("Long cycles",
                             "Your cycles are usually longer than 38 days. If this continues, mention it to a doctor.", FIGO),
    "no_period_doctor": ("No period for a while",
                         "It has been more than 90 days since your last logged period. If you have not had a "
                         "period, talk to a doctor.", CONVENTION),
    "teen_irregular_normal": ("Cycles settle over time",
                              "In the first years after periods start, irregular cycles are common.", FIGO),
    # from the symptom log (symptom_analysis.py)
    "pain_worsening_doctor": ("Your period pain is getting worse",
                              "Your logged period pain has been increasing over recent periods. "
                              "Pain that gets worse over time is worth talking to a doctor about.", CONVENTION),
    "prolonged_bleeding_doctor": ("Long periods",
                                  "At least one recent period lasted more than 8 days. If this happens again, "
                                  "talk to a doctor.", FIGO),
    "cyclical_symptoms": ("Symptoms before your period",
                          "Some symptoms you log tend to appear in the week before your period. Knowing this can "
                          "help you plan; if they seriously affect your life, talk to a doctor.", CONVENTION),
    "lifestyle_link": ("A pattern in your log",
                       "In your log, one of your habits and your cycles have moved together over many months. "
                       "This does not prove one causes the other.", CONVENTION),
    "keep_logging": ("Keep logging",
                     "A few more logged periods will let us estimate your next one and spot changes.", CONVENTION),
}


def _item(key, priority):
    title, message, source = MESSAGES[key]
    return dict(key=key, title=title, message=message, source=source, priority=priority, review_status=REVIEW)


def build_guidance(menstrual_envelope, age=None, period_pain=None, symptom_summary=None):
    """
    menstrual_envelope: output of analyse_cycles().
    period_pain: optional 'none' | 'mild' | 'moderate' | 'severe'; taken from symptom_summary when not given.
    symptom_summary: optional output of symptom_analysis.analyse_symptoms().
    """
    summary = symptom_summary or {}
    period_pain = period_pain or summary.get("typical_period_pain")
    if menstrual_envelope["status"] in ("paused", "error"):
        return dict(status="no_guidance", reason=menstrual_envelope["status"], items=[])
    r = menstrual_envelope["result"]
    codes = {w["code"] for w in menstrual_envelope["warnings"]}
    teen = age is not None and age < 18
    keys = {}

    def add(key, priority):
        keys[key] = min(priority, keys.get(key, priority))

    # cycle guidance
    if "NO_PERIOD_90_DAYS" in codes:
        add("no_period_doctor", 1)
    flags = set(r.get("regularity_flags") or [])
    if "frequent" in flags:
        add("frequent_explained", 2)
    if "infrequent" in flags:
        add("infrequent_explained", 2)
    if "variation_above_figo" in flags:
        add("teen_irregular_normal" if teen else "irregular_explained", 2)
    if menstrual_envelope["status"] == "insufficient_data" and r.get("cycle_regularity") == "insufficient_history":
        add("keep_logging", 4)

    # period pain
    if period_pain == "severe":
        add("severe_pain_doctor", 1)
    if period_pain in ("moderate", "severe"):
        add("exercise_for_period_pain", 2)
        add("gentle_options", 3)

    # symptom log findings
    if summary.get("pain_trend") == "worsening":
        add("pain_worsening_doctor", 1)
    if summary.get("prolonged_bleeding_periods"):
        add("prolonged_bleeding_doctor", 1)
    if summary.get("cyclical_symptoms"):
        add("cyclical_symptoms", 3)
    if summary.get("lifestyle_links"):
        add("lifestyle_link", 4)

    # activity for everyone, by age group
    add("activity_teen" if teen else "activity_adult", 3)
    add("less_sitting", 5)

    items = sorted((_item(k, p) for k, p in keys.items()), key=lambda i: (i["priority"], i["key"]))
    return dict(status="guidance", items=items)
