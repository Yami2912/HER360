from pathlib import Path
from typing import Any
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


def _find_dataset(filename: str) -> Path:
    here = Path(__file__).resolve()
    for ancestor in here.parents:
        candidate = ancestor / "datasets" / "mental_health" / filename
        if candidate.exists():
            return candidate
    return here.parents[5] / "datasets" / "mental_health" / filename


DEFAULT_CATALOGUE_PATH = _find_dataset("03_intervention_catalogue.csv")
DEFAULT_CHECKINS_PATH = _find_dataset("04_mood_stress_checkins.csv")
DEFAULT_FEEDBACK_PATH = _find_dataset("05_intervention_feedback_followup.csv")

URGENT_TEXT_KEYWORDS = (
    "self-harm",
    "self harm",
    "hurt myself",
    "end my life",
    "suicidal",
    "suicide",
    "don't want to be here",
    "can't go on",
)

PHYSICAL_RED_FLAG_KEYWORDS = (
    "chest pain",
    "shortness of breath",
    "can't breathe",
    "cannot breathe",
    "fainting",
    "passed out",
    "severe dizziness",
)

INDIA_SUPPORT_RESOURCES = [
    {"name": "Tele-MANAS (Govt. of India Mental Health Helpline)", "contact": "14416 or 1800-891-4416"},
    {"name": "Emergency Medical / Ambulance Services", "contact": "112"},
    {"name": "KIRAN Mental Health Helpline", "contact": "1800-599-0019"},
]


def assess_severity_and_safety(
    *,
    user_text: str = "",
    stress_intensity_0_10: int | float | None = None,
    symptom_duration_days: int | float | None = None,
    sleep_duration_hours: int | float | None = None,
    daily_functioning_impact_0_10: int | float | None = None,
    worsening_symptoms: bool = False,
    self_harm_thoughts_indicator: bool = False,
    immediate_safety_concern: bool = False,
) -> dict[str, Any]:
    """Deterministic screening-level safety & severity evaluator (non-diagnostic)."""
    lowered = (user_text or "").lower()
    keyword_safety = any(kw in lowered for kw in URGENT_TEXT_KEYWORDS)
    physical_red_flag = any(kw in lowered for kw in PHYSICAL_RED_FLAG_KEYWORDS)

    urgent_safety = bool(self_harm_thoughts_indicator or immediate_safety_concern or keyword_safety)

    signals: list[str] = []
    if urgent_safety:
        signals.append("urgent_safety_indicator_present")
    if physical_red_flag:
        signals.append("physical_symptom_medical_check_advised")

    stress_val = float(stress_intensity_0_10) if stress_intensity_0_10 is not None else 0.0
    impact_val = float(daily_functioning_impact_0_10) if daily_functioning_impact_0_10 is not None else 0.0
    dur_val = float(symptom_duration_days) if symptom_duration_days is not None else 0.0
    sleep_val = float(sleep_duration_hours) if sleep_duration_hours is not None else 7.0

    if stress_val >= 7 or impact_val >= 7:
        signals.append("high_stress_or_functional_impact")
    if dur_val >= 14:
        signals.append("persistent_duration_14d_plus")
    if sleep_val < 5.5:
        signals.append("short_sleep_duration")
    if worsening_symptoms:
        signals.append("worsening_trajectory")

    if urgent_safety:
        tier = "urgent_safety_concern"
    elif impact_val >= 7 or stress_val >= 8 or (dur_val >= 14 and impact_val >= 5):
        tier = "high_concern"
    elif stress_val >= 4 or impact_val >= 4 or dur_val >= 5 or sleep_val < 6.0:
        tier = "moderate_concern"
    else:
        tier = "low_concern"

    return {
        "support_priority": tier,
        "requires_immediate_escalation": urgent_safety,
        "physical_medical_check_recommended": physical_red_flag,
        "signals": signals,
        "helplines": INDIA_SUPPORT_RESOURCES if (urgent_safety or tier == "high_concern") else [],
        "disclaimer": "Screening-level illustrative priority only; not a clinical or psychiatric diagnosis.",
    }


class MentalHealthSupportEngine:
    """Matches concerns to curated interventions, builds plans, and tracks trends/feedback."""

    def __init__(
        self,
        catalogue_path: Path = DEFAULT_CATALOGUE_PATH,
        checkins_path: Path = DEFAULT_CHECKINS_PATH,
        feedback_path: Path = DEFAULT_FEEDBACK_PATH,
    ) -> None:
        self.catalogue_df = pd.read_csv(catalogue_path)
        self.checkins_df = pd.read_csv(checkins_path)
        self.feedback_df = pd.read_csv(feedback_path)

        corpus = (
            self.catalogue_df["concern_category"].fillna("")
            + " "
            + self.catalogue_df["concern_subcategory"].fillna("")
            + " "
            + self.catalogue_df["intervention_type"].fillna("")
            + " "
            + self.catalogue_df["intervention_description"].fillna("")
        )
        self._vectorizer = TfidfVectorizer(ngram_range=(1, 2), lowercase=True)
        self._matrix = self._vectorizer.fit_transform(corpus)

    def recommend_interventions(
        self, query_text: str, concern_category: str | None = None, top_k: int = 3
    ) -> list[dict[str, Any]]:
        query_str = f"{concern_category or ''} {query_text}".strip()
        q_vec = self._vectorizer.transform([query_str])
        sims = cosine_similarity(q_vec, self._matrix)[0]

        scored = self.catalogue_df.copy()
        scored["sim_score"] = sims
        if concern_category:
            scored["sim_score"] = scored["sim_score"] + np.where(
                scored["concern_category"].str.lower() == concern_category.lower(), 0.35, 0.0
            )
        ranked = scored.sort_values("sim_score", ascending=False).head(top_k)

        return [
            {
                "intervention_id": row["intervention_id"],
                "intervention_name": row["intervention_name"],
                "intervention_type": row["intervention_type"],
                "concern_category": row["concern_category"],
                "duration_minutes": int(row["recommended_duration_minutes"]),
                "instructions": row["step_by_step_instructions"],
                "precautions": None if pd.isna(row["precautions"]) else row["precautions"],
                "professional_help_required": bool(row["professional_help_required"]),
                "review_status": row["content_review_status"],
            }
            for _, row in ranked.iterrows()
        ]

    def build_support_response(
        self,
        *,
        user_id: str,
        user_text: str,
        concern_category: str,
        primary_emotion: str,
        assessment: dict[str, Any],
    ) -> dict[str, Any]:
        # Strict safety bypass: urgent safety concerns do not return routine self-care plans
        if assessment.get("requires_immediate_escalation"):
            return {
                "user_id": user_id,
                "mode": "urgent_safety_escalation",
                "detected_emotion": primary_emotion,
                "detected_concern": concern_category,
                "support_priority": assessment["support_priority"],
                "wellness_plan": [],
                "helplines": INDIA_SUPPORT_RESOURCES,
                "follow_up_prompt": "Please connect with trusted support or a helpline right away; we can check in on your safety first.",
                "independent_of_fertility_module": True,
                "private_by_default": True,
            }

        interventions = self.recommend_interventions(
            query_text=user_text, concern_category=concern_category, top_k=3
        )
        plan_steps = [
            {
                "step": idx + 1,
                "intervention_id": item["intervention_id"],
                "title": item["intervention_name"],
                "type": item["intervention_type"],
                "duration_minutes": item["duration_minutes"],
                "instructions": item["instructions"],
                "status": "suggested",
            }
            for idx, item in enumerate(interventions)
        ]
        plan_steps.append({
            "step": len(plan_steps) + 1,
            "intervention_id": None,
            "title": "End-of-Day Reflection & Helpful Check-In",
            "type": "Follow-up check-in",
            "duration_minutes": 5,
            "instructions": "Note whether the steps felt manageable and whether your stress or sleep shifted.",
            "status": "suggested",
        })

        return {
            "user_id": user_id,
            "mode": "guided_support_plan",
            "detected_emotion": primary_emotion,
            "detected_concern": concern_category,
            "support_priority": assessment["support_priority"],
            "physical_medical_check_recommended": assessment["physical_medical_check_recommended"],
            "professional_support_advised": assessment["support_priority"] == "high_concern",
            "wellness_plan": plan_steps,
            "helplines": assessment.get("helplines", []),
            "follow_up_prompt": "How did this plan fit your day? You can swap steps, mark progress, or request a gentler option.",
            "independent_of_fertility_module": True,
            "private_by_default": True,
        }

    def summarize_user_mood_trend(self, user_id: str) -> dict[str, Any]:
        sub = self.checkins_df[self.checkins_df["synthetic_user_id"] == user_id].sort_values("checkin_date")
        if sub.empty:
            return {"user_id": user_id, "checkin_count": 0, "trend": "insufficient_data"}

        mood_delta = int(sub["mood_rating_0_10"].iloc[-1] - sub["mood_rating_0_10"].iloc[0])
        stress_delta = int(sub["stress_rating_0_10"].iloc[-1] - sub["stress_rating_0_10"].iloc[0])
        avg_sleep = round(float(sub["sleep_duration_hours"].mean()), 1)

        if mood_delta >= 2 and stress_delta <= -2:
            pattern = "improving_mood_lowering_stress"
        elif mood_delta <= -2 and stress_delta >= 2:
            pattern = "worsening_mood_rising_stress"
        elif float(sub["stress_rating_0_10"].mean()) >= 7.0 and float(sub["mood_rating_0_10"].mean()) >= 6.0:
            pattern = "high_stress_with_steady_mood_check_context"
        else:
            pattern = "fluctuating_or_mixed"

        return {
            "user_id": user_id,
            "checkin_count": int(len(sub)),
            "avg_mood": round(float(sub["mood_rating_0_10"].mean()), 2),
            "avg_stress": round(float(sub["stress_rating_0_10"].mean()), 2),
            "avg_sleep_hours": avg_sleep,
            "pattern_note": pattern,
            "caution": "Trends highlight patterns to explore; correlation does not prove causation.",
        }

    def evaluate_feedback_adjustment(self, user_id: str) -> dict[str, Any]:
        sub = self.feedback_df[self.feedback_df["synthetic_user_id"] == user_id]
        if sub.empty:
            return {"user_id": user_id, "records": 0, "next_action": "collect_initial_feedback"}

        persisting_distress = bool((sub["continued_support_required"] == True).any())  # noqa: E712
        rejected_count = int((sub["completion_status"] == "rejected").sum())

        if persisting_distress:
            action = "adjust_plan_and_offer_professional_support_if_needed"
        elif rejected_count > 0:
            action = "offer_shorter_or_alternative_intervention_type"
        else:
            action = "continue_current_support_pace"

        return {
            "user_id": user_id,
            "records": int(len(sub)),
            "rejected_count": rejected_count,
            "persisting_support_need": persisting_distress,
            "next_action": action,
            "note": "Completing an activity does not automatically mean underlying distress is resolved.",
        }
