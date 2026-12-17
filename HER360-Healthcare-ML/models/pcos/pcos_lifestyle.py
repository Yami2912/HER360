"""
HER360 PCOS: lifestyle recommendations (v1). Rules only, no model; every target cites the guideline.

Personalised by age group, whether the user has been diagnosed, her goal (stay healthy / lose weight / avoid regaining),
her symptoms, and, when she logs them, how her own activity compares with the target.

Source: 2023 International Evidence-based Guideline for the Assessment and Management of PCOS
(Teede et al., Human Reproduction 2023, doi:10.1093/humrep/dead156; recommendations also in J Clin Endocrinol Metab,
doi:10.1210/clinem/dgad463)
  rec 3.3.1  no evidence that any one diet composition is better than another
  rec 3.3.2  any diet consistent with population healthy-eating guidelines; tailor to the person's preferences
  rec 3.4.3  adults 18-64: 150-300 min/week moderate OR 75-150 min/week vigorous, plus muscle strengthening on
             2 non-consecutive days; for modest weight loss or preventing regain: >= 250 min/week moderate OR
             150 min/week vigorous; limit sedentary time (sitting, screens)
             adolescents: >= 60 min/day moderate-to-vigorous, muscle- and bone-strengthening >= 3 times/week
  rec 3.4.5  aerobic activity in bouts of at least 10 minutes
Items marked "project" are general wellbeing advice, not guideline numbers. Everything is for clinical review.
What this never does: prescribe medicines, set calorie targets or weight-loss percentages.
"""
GUIDELINE = "2023 International PCOS Guideline (Teede et al., doi:10.1093/humrep/dead156)"
REVIEW = "needs_clinical_review"


def _item(key, category, title, message, source, priority=2, target=None):
    return dict(key=key, category=category, title=title, message=message, source=source, priority=priority,
                target=target, review_status=REVIEW)


def activity_targets(age=None, goal="health"):
    """Weekly targets from rec 3.4.3. goal: 'health' | 'weight_loss' | 'prevent_regain'."""
    if age is not None and age < 18:
        return dict(group="adolescent", moderate_min_per_week=420, moderate_min_per_day=60, vigorous_min_per_week=None,
                    strength_days_per_week=3, note="at least 60 minutes every day, moderate to vigorous")
    if goal in ("weight_loss", "prevent_regain"):
        return dict(group="adult", moderate_min_per_week=250, vigorous_min_per_week=150, strength_days_per_week=2,
                    note="at least 250 min moderate or 150 min vigorous per week")
    return dict(group="adult", moderate_min_per_week=150, moderate_upper=300, vigorous_min_per_week=75,
                strength_days_per_week=2, note="150-300 min moderate or 75-150 min vigorous per week")


def recommend(age=None, diagnosed=False, goal="health", risk_band=None, symptoms=None, recent=None, diet_preference=None):
    """
    symptoms: dict of yes/no answers (irregular_cycles, weight_gain, excess_hair_growth, skin_darkening, pimples)
              or a list of symptom names from the log (low_mood, fatigue ...).
    recent:   optional weekly averages from the lifestyle log: {"moderate_min": .., "vigorous_min": ..,
              "strength_days": .., "sitting_hours_per_day": .., "sleep_hours": ..}
    diet_preference: e.g. "vegetarian", "eggetarian", "non_vegetarian", "vegan" (free text is fine).
    """
    sym = set(k for k, v in symptoms.items() if v) if isinstance(symptoms, dict) else set(symptoms or [])
    t = activity_targets(age, goal)
    items = []
    teen = t["group"] == "adolescent"

    # ---- physical activity (rec 3.4.3, 3.4.5) ----
    if teen:
        items.append(_item("activity_teen", "exercise", "Move at least 60 minutes a day",
                           "Aim for at least 60 minutes of moderate to vigorous activity every day (brisk walking, cycling, "
                           "dance, sport), with muscle- and bone-strengthening activities such as skipping, climbing or body-"
                           "weight exercises at least 3 times a week.", f"{GUIDELINE}, rec 3.4.3", 1, t))
    else:
        weight_goal = goal in ("weight_loss", "prevent_regain")
        items.append(_item("activity_adult", "exercise",
                           "Aim for 250 minutes of activity a week" if weight_goal else "Aim for 150-300 minutes of activity a week",
                           ("For weight loss or to avoid regaining weight, the guideline suggests at least 250 minutes a week of "
                            "moderate activity (brisk walking, cycling, swimming), or 150 minutes of vigorous activity (running, "
                            "fast cycling, aerobics)." if weight_goal else
                            "Aim for 150-300 minutes a week of moderate activity (brisk walking, cycling, dancing), or "
                            "75-150 minutes of vigorous activity (running, skipping, fast cycling), spread over the week."),
                           f"{GUIDELINE}, rec 3.4.3", 1, t))
        items.append(_item("strength", "exercise", "Strength training 2 days a week",
                           "Add muscle-strengthening exercise (body-weight squats, lunges, resistance bands, weights, yoga "
                           "strength poses) on 2 days a week that are not back to back.", f"{GUIDELINE}, rec 3.4.3", 2, t))
    items.append(_item("bouts", "exercise", "Short bouts count",
                       "Activity counts in bouts of 10 minutes or more, so three brisk 10-minute walks add up to 30 minutes.",
                       f"{GUIDELINE}, rec 3.4.5", 3))
    items.append(_item("sitting", "exercise", "Sit less",
                       "Break up long sitting and screen time; standing up or moving lightly every hour already helps.",
                       f"{GUIDELINE}, rec 3.4.3", 3))

    # ---- personal gap from the log ----
    if recent and not teen:
        mod, vig = recent.get("moderate_min") or 0, recent.get("vigorous_min") or 0
        equiv = mod + 2 * vig                     # 1 min vigorous ~ 2 min moderate (guideline's 150 vs 75 equivalence)
        need = t["moderate_min_per_week"]
        if equiv < need:
            items.append(_item("activity_gap", "exercise", f"About {round(need - equiv)} more active minutes a week",
                               f"Last week you logged about {round(equiv)} moderate-equivalent minutes; the target is {need}. "
                               f"Adding {max(10, round((need - equiv) / 7))} minutes a day would get you there.",
                               f"{GUIDELINE}, rec 3.4.3", 1))
        else:
            items.append(_item("activity_met", "exercise", "You met the activity target",
                               f"Last week you logged about {round(equiv)} moderate-equivalent minutes (target {need}). Keep it up.",
                               f"{GUIDELINE}, rec 3.4.3", 3))
        sd = recent.get("strength_days")
        if sd is not None and sd < t["strength_days_per_week"]:
            items.append(_item("strength_gap", "exercise", "Add a strength day",
                               f"You logged {sd} strength day(s) last week; the target is {t['strength_days_per_week']}.",
                               f"{GUIDELINE}, rec 3.4.3", 2))

    # ---- diet (rec 3.3.1, 3.3.2) ----
    pref = (diet_preference or "").strip().lower()
    examples = ("dal, rajma, chana, paneer, curd, sprouts, millets (jowar, bajra, ragi), vegetables and fruit"
                if pref in ("vegetarian", "eggetarian", "jain") else
                "dal, chana, tofu, soy, millets, nuts, seeds, vegetables and fruit" if pref == "vegan" else
                "dal, eggs, fish, chicken, curd, millets, vegetables and fruit")
    items.append(_item("diet_any_healthy", "diet", "No special 'PCOS diet' is needed",
                       "The guideline found no single diet better than another for PCOS. Any balanced, healthy way of eating "
                       "that suits you works, and the best one is the one you can keep up.", f"{GUIDELINE}, rec 3.3.1, 3.3.2", 1))
    items.append(_item("diet_plate", "diet", "Build balanced plates",
                       f"Fill half the plate with vegetables, a quarter with protein and a quarter with whole grains. "
                       f"Examples that fit your preference: {examples}. Prefer whole grains over refined (maida, white bread), "
                       f"and limit sugary drinks, sweets and fried snacks.",
                       f"{GUIDELINE}, rec 3.3.2 (population healthy-eating guidance)", 2))
    if "weight_gain" in sym or goal in ("weight_loss", "prevent_regain"):
        items.append(_item("diet_weight", "diet", "Small, steady changes",
                           "For weight, steady habits work better than strict diets: regular meals, portion awareness, fewer "
                           "sugary drinks and snacks. A dietitian can tailor this to you.",
                           f"{GUIDELINE}, rec 3.3.2", 2))

    # ---- symptom-specific (project, pointing to the doctor where the guideline does) ----
    if "excess_hair_growth" in sym or "pimples" in sym or "acne" in sym:
        items.append(_item("skin_hair", "symptoms", "Skin and hair symptoms are treatable",
                           "Excess hair growth and acne linked to PCOS can be treated. Mention them to your doctor rather than "
                           "only treating them at home.", f"{GUIDELINE}, section 1.2-1.3 (hyperandrogenism assessment)", 2))
    if "skin_darkening" in sym:
        items.append(_item("skin_dark", "symptoms", "Mention skin darkening",
                           "Dark, velvety skin on the neck or armpits can be linked to insulin resistance. Mention it to your doctor.",
                           "project, for clinical review", 2))
    if sym & {"low_mood", "fatigue", "irritability"}:
        items.append(_item("mood", "wellbeing", "Look after your mood",
                           "Low mood and anxiety are more common with PCOS. If you often feel low or anxious, talk to a doctor or "
                           "counsellor: it is part of PCOS care, not separate from it.",
                           f"{GUIDELINE}, section 2 (emotional wellbeing)", 1))
    items.append(_item("sleep", "wellbeing", "Keep a regular sleep routine",
                       "Regular sleep and wake times help energy, appetite and mood. Most adults feel best with 7-9 hours.",
                       "project (general sleep advice), for clinical review", 3))
    if diagnosed:
        items.append(_item("follow_up", "care", "Keep regular check-ups",
                           "With PCOS, the guideline recommends regular checks of weight, blood pressure, blood sugar and "
                           "cholesterol. Ask your doctor how often.", f"{GUIDELINE}, rec 1.8-1.9", 2))
    elif risk_band in ("moderate", "higher"):
        items.append(_item("see_doctor", "care", "Talk to a doctor",
                           "Your screen shows features linked to PCOS. A doctor can check whether you have it.",
                           f"{GUIDELINE}, rec 1.1-1.3", 1))
    items.sort(key=lambda i: (i["priority"], i["category"]))
    return dict(feature="pcos_lifestyle", status="success", targets=t, items=items,
                note="Lifestyle advice is general guidance, not a treatment plan. All wording is for clinical review.",
                version="v1")
