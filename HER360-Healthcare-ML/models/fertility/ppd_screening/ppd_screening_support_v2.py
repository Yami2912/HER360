from dataclasses import dataclass, field
from datetime import date, datetime, timezone
import math
import re
from typing import Any

from app.services.postpartum.scoring_and_safety import ScreeningAssessment, TELE_MANAS_NUMBERS

REVIEWED_SUPPORT_LIBRARY: list[dict[str, Any]] = [
    {
        "id": "PPD-SUP-OVERWHELM",
        "concern": "overwhelmed",
        "title": "Small Daily Micro-Plan & Grounding",
        "steps": [
            "Pick just one small practical task for today and set everything else aside.",
            "Do a 3-minute slow breathing or 5-4-3-2-1 grounding check-in.",
        ],
        "review_status": "awaiting_clinical_review",
    },
    {
        "id": "PPD-SUP-LONELY",
        "concern": "lonely",
        "title": "Gentle Connection & Trusted Check-In",
        "steps": [
            "Send a low-pressure message to one trusted family member, friend, or peer.",
            "Schedule a short daily check-in window when you feel open to talking.",
        ],
        "review_status": "awaiting_clinical_review",
    },
    {
        "id": "PPD-SUP-REST",
        "concern": "exhausted_sleep",
        "title": "Rest-Support & Baby-Care Share Plan",
        "steps": [
            "Identify one block of rest or sleep where a trusted helper covers baby care.",
            "Keep today's rest goal realistic around your current recovery and sleep quality.",
        ],
        "review_status": "awaiting_clinical_review",
    },
    {
        "id": "PPD-SUP-ANXIETY",
        "concern": "anxious",
        "title": "Calm-Body Reset & Care Pathway Guide",
        "steps": [
            "Try a 2-minute paced exhale to steady physical tension.",
            "Note any recurring anxious thoughts to share with a clinician or counsellor.",
        ],
        "review_status": "awaiting_clinical_review",
    },
    {
        "id": "PPD-SUP-BONDING",
        "concern": "disconnected",
        "title": "Low-Pressure Bonding & Recovery Support",
        "steps": [
            "Remember that emotional warmth and bonding can grow gradually without guilt.",
            "Choose a gentle recovery activity—like light hydration, rest, or calm reading.",
        ],
        "review_status": "awaiting_clinical_review",
    },
    {
        "id": "PPD-SUP-PROFESSIONAL",
        "concern": "persistent_sadness_care",
        "title": "Professional Assessment & Support Pathway",
        "steps": [
            "Consider scheduling a conversation with a qualified healthcare or mental-health professional.",
            "Bring recent mood and screening notes so you don't have to recount everything from memory.",
        ],
        "review_status": "awaiting_clinical_review",
    },
]


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def _tfidf_cosine_similarity(
    query: str, doc_tokens: list[str], all_docs: list[list[str]]
) -> float:
    q_tokens = _tokenize(query)
    if not q_tokens or not doc_tokens:
        return 0.0
    n_docs = max(1, len(all_docs))
    vocab = set(q_tokens) | set(doc_tokens)
    idf: dict[str, float] = {}
    for term in vocab:
        df = sum(1 for d in all_docs if term in set(d))
        idf[term] = math.log((1 + n_docs) / (1 + df)) + 1.0

    def vec(tokens: list[str]) -> dict[str, float]:
        counts: dict[str, int] = {}
        for t in tokens:
            counts[t] = counts.get(t, 0) + 1
        total = float(len(tokens))
        return {t: (c / total) * idf.get(t, 1.0) for t, c in counts.items() if t in idf}

    qv = vec(q_tokens)
    dv = vec(doc_tokens)
    dot = sum(qv.get(k, 0.0) * dv.get(k, 0.0) for k in vocab)
    q_norm = math.sqrt(sum(v * v for v in qv.values()))
    d_norm = math.sqrt(sum(v * v for v in dv.values()))
    if q_norm == 0.0 or d_norm == 0.0:
        return 0.0
    return dot / (q_norm * d_norm)


def rank_support_modules(concern_text: str, top_k: int = 2) -> list[dict[str, Any]]:
    docs = [
        _tokenize(f"{item['concern']} {item['title']} {' '.join(item['steps'])}")
        for item in REVIEWED_SUPPORT_LIBRARY
    ]
    scored = []
    for item, d_toks in zip(REVIEWED_SUPPORT_LIBRARY, docs):
        sim = _tfidf_cosine_similarity(concern_text, d_toks, docs)
        scored.append((sim, item))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [dict(item, similarity_score=round(sim, 4)) for sim, item in scored[:top_k]]


@dataclass
class PostpartumProfile:
    user_id: str
    delivery_date: date | None = None
    mood_logs: list[dict[str, Any]] = field(default_factory=list)
    screening_history: list[ScreeningAssessment] = field(default_factory=list)
    feedback_history: list[dict[str, Any]] = field(default_factory=list)
    partner_ppd_shared: bool = False  # Strictly off by default


class PostpartumSupportService:
    def __init__(self) -> None:
        self.profiles: dict[str, PostpartumProfile] = {}

    def get_or_create_profile(
        self, user_id: str, delivery_date: date | None = None
    ) -> PostpartumProfile:
        prof = self.profiles.get(user_id)
        if prof is None:
            prof = PostpartumProfile(user_id=user_id, delivery_date=delivery_date)
            self.profiles[user_id] = prof
        elif delivery_date is not None and prof.delivery_date is None:
            prof.delivery_date = delivery_date
        return prof

    def log_wellbeing(
        self,
        user_id: str,
        mood_label: str,
        sleep_quality: str | None = None,
        fatigue_level: str | None = None,
        concern_note: str = "",
        now: datetime | None = None,
    ) -> dict[str, Any]:
        ts = now or datetime.now(timezone.utc)
        prof = self.get_or_create_profile(user_id)
        entry = {
            "timestamp": ts.isoformat(),
            "mood_label": mood_label,
            "sleep_quality": sleep_quality,
            "fatigue_level": fatigue_level,
            "concern_note": concern_note,
        }
        prof.mood_logs.append(entry)
        return entry

    def build_support_plan(
        self,
        user_id: str,
        assessment: ScreeningAssessment,
        *,
        concern_text: str = "",
        sleep_quality: str | None = None,
        fatigue_level: str | None = None,
    ) -> dict[str, Any]:
        prof = self.get_or_create_profile(user_id)
        prof.screening_history.append(assessment)

        # Safety interruption: urgent self-harm or psychiatric emergency bypasses self-care plans.
        if assessment.requires_immediate_escalation:
            return {
                "mode": "urgent_safety_escalation",
                "self_care_plan": [],
                "professional_care_recommended": True,
                "helplines": assessment.helplines,
                "follow_up_interval_days": 1,
                "partner_shared": False,
            }

        combined_query = " ".join(
            part
            for part in (
                concern_text,
                "exhausted sleep fatigue"
                if (sleep_quality in ("poor", "very_poor") or fatigue_level == "high")
                else "",
                "sadness care support"
                if assessment.risk_tier in ("moderate_follow_up", "high_support_recommended")
                else "",
            )
            if part
        ).strip()
        matched = rank_support_modules(combined_query or "overwhelmed rest daily support", top_k=2)
        plan_steps: list[str] = []
        for mod in matched:
            plan_steps.extend(mod["steps"])

        needs_pro = assessment.risk_tier == "high_support_recommended"
        follow_up_days = 3 if needs_pro else (7 if assessment.risk_tier == "moderate_follow_up" else 14)
        return {
            "mode": "guided_support_plan",
            "risk_tier": assessment.risk_tier,
            "matched_modules": matched,
            "self_care_plan": plan_steps,
            "recovery_guidance": [
                "Prioritise hydration, gentle rest, and recovery check-ins at your own pace.",
                "Optional reminders can be adjusted or paused anytime.",
            ],
            "professional_care_recommended": needs_pro,
            "helplines": list(TELE_MANAS_NUMBERS) if needs_pro else [],
            "follow_up_interval_days": follow_up_days,
            "partner_shared": False,  # Never shared to partner by default
        }

    def record_feedback(
        self,
        user_id: str,
        helpful: bool,
        manageable_step: str | None = None,
        adjust_plan: bool = False,
    ) -> dict[str, Any]:
        prof = self.get_or_create_profile(user_id)
        rec = {
            "helpful": helpful,
            "manageable_step": manageable_step,
            "adjust_plan": adjust_plan,
            "next_action": "simplify_next_plan"
            if (not helpful or adjust_plan)
            else "keep_or_pace_gradually",
        }
        prof.feedback_history.append(rec)
        return rec

    def partner_view(
        self, *, user_id: str, explicit_partner_consent_granted: bool = False
    ) -> dict[str, Any]:
        """Never exposes screening answers, scores, mood logs, or support conversations unless explicitly granted."""
        prof = self.get_or_create_profile(user_id)
        if not explicit_partner_consent_granted:
            return {
                "shared": False,
                "reason": "ppd_permission_not_granted",
                "profile_exists": prof is not None,
            }
        return {
            "shared": True,
            "summary_only": True,
            "has_postpartum_profile": True,
        }

from app.services.postpartum.scoring_and_safety import evaluate_screening, score_epds_item
from app.services.postpartum.support_engine import PostpartumSupportService, rank_support_modules


def test_epds_scoring_and_missing_item_handling():
    assert score_epds_item(1, 2) == 2
    assert score_epds_item(3, 0) == 3
    assert score_epds_item(4, None) is None

    partial = evaluate_screening(user_id="m1", raw_answers={1: 1, 2: 1})
    assert partial.total_score is None
    assert partial.answered_count == 2
    assert partial.risk_tier == "low_or_routine"


def test_moderate_threshold_includes_exact_ten():
    answers = {1: 2, 2: 2, 4: 2, 3: 2, 5: 3, 6: 3, 7: 3, 8: 3, 9: 3, 10: 3}
    # Reverse-scored 3 on item 10 -> 0 (no self-harm flag); sum = 2+2+2+1+0+0+0+0+0+0 = 7
    # Use a 10-item complete set summing to 10 with item 10 raw=3 (scored 0)
    answers = {1: 3, 2: 3, 3: 2, 4: 2, 5: 3, 6: 3, 7: 3, 8: 3, 9: 3, 10: 3}
    # scored: 3+3+1+2+0+0+0+0+0+0 = 9 -> adjust q1 to 3, q2 to 3, q4 to 3 (9) + q3 raw=2 (1) = 10
    answers = {1: 3, 2: 3, 3: 2, 4: 3, 5: 3, 6: 3, 7: 3, 8: 3, 9: 3, 10: 3}
    assessment = evaluate_screening(user_id="m_mod", raw_answers=answers)
    assert assessment.total_score == 10
    assert assessment.self_harm_flag is False
    assert assessment.risk_tier == "moderate_follow_up"


def test_self_harm_item_triggers_immediate_escalation_even_with_low_total():
    answers = {i: 0 for i in range(1, 10)}
    answers[10] = 2
    assessment = evaluate_screening(user_id="m2", raw_answers=answers)
    assert assessment.self_harm_flag is True
    assert assessment.requires_immediate_escalation is True
    assert assessment.risk_tier == "urgent_safety_escalation"
    assert len(assessment.helplines) > 0

    svc = PostpartumSupportService()
    plan = svc.build_support_plan(user_id="m2", assessment=assessment, concern_text="feeling overwhelmed")
    assert plan["mode"] == "urgent_safety_escalation"
    assert plan["self_care_plan"] == []
    assert plan["professional_care_recommended"] is True


def test_personalised_support_matching_feedback_and_partner_privacy():
    matches = rank_support_modules("I feel exhausted and cannot get enough rest", top_k=2)
    assert len(matches) == 2
    assert matches[0]["id"] == "PPD-SUP-REST"

    # Raw 1 on items 1-9 (1+1+2+1+2+2+2+2+2 = 15) and raw 3 on item 10 (reverse-scored 0 -> no self-harm flag)
    answers = {i: 1 for i in range(1, 10)}
    answers[10] = 3
    assessment = evaluate_screening(user_id="m3", raw_answers=answers)
    assert assessment.self_harm_flag is False
    assert assessment.total_score is not None and assessment.total_score >= 10

    svc = PostpartumSupportService()
    svc.log_wellbeing(
        user_id="m3",
        mood_label="tired",
        sleep_quality="poor",
        fatigue_level="high",
        concern_note="need rest",
    )
    plan = svc.build_support_plan(
        user_id="m3",
        assessment=assessment,
        concern_text="need rest",
        sleep_quality="poor",
        fatigue_level="high",
    )
    assert plan["mode"] == "guided_support_plan"
    assert plan["professional_care_recommended"] is True
    assert plan["partner_shared"] is False

    fb = svc.record_feedback(user_id="m3", helpful=False, adjust_plan=True)
    assert fb["next_action"] == "simplify_next_plan"

    private_view = svc.partner_view(user_id="m3", explicit_partner_consent_granted=False)
    assert private_view["shared"] is False
    assert private_view["reason"] == "ppd_permission_not_granted"

import pathlib
p = pathlib.Path("/content/HER360/HER360-Healthcare-ML/fertility/backend/app/services/postpartum")
print(sorted(f.name for f in p.iterdir()))

import os


os.chdir("/content/HER360/HER360-Healthcare-ML")
!python -m pytest tests/fertility -q

os.chdir("/content/HER360/HER360-Healthcare-ML/fertility/backend")
!PYTHONPATH=. python -m pytest tests -q
