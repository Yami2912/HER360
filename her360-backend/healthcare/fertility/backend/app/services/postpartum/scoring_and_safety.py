from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Literal

# Standard EPDS item scoring:
# Items 1, 2, 4 score 0, 1, 2, 3.
# Items 3, 5, 6, 7, 8, 9, 10 score in reverse: 3, 2, 1, 0.
FORWARD_ITEMS = {1, 2, 4}
REVERSE_ITEMS = {3, 5, 6, 7, 8, 9, 10}

# Placeholder thresholds pending qualified clinician review for HER360's target population.
MODERATE_THRESHOLD = 10
HIGH_THRESHOLD = 13

TELE_MANAS_NUMBERS = ("14416", "1800-89-14416")


def _utc(dt: datetime | None = None) -> datetime:
    if dt is None:
        return datetime.now(timezone.utc)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def score_epds_item(question_number: int, raw_choice: int | None) -> int | None:
    """Return 0-3 item score or None if skipped/missing (never treat missing as symptom)."""
    if raw_choice is None:
        return None
    if question_number not in range(1, 11):
        raise ValueError("epds_question_out_of_range")
    if type(raw_choice) is not int or raw_choice not in (0, 1, 2, 3):
        raise ValueError("invalid_epds_choice")
    if question_number in FORWARD_ITEMS:
        return raw_choice
    return 3 - raw_choice


@dataclass
class ScreeningAssessment:
    user_id: str
    answers_by_question: dict[int, int | None]
    scored_items: dict[int, int | None]
    answered_count: int
    total_score: int | None
    self_harm_flag: bool
    emergency_psych_flag: bool
    risk_tier: Literal["low_or_routine", "moderate_follow_up", "high_support_recommended", "urgent_safety_escalation"]
    requires_immediate_escalation: bool
    helplines: list[str] = field(default_factory=list)
    clinical_review_note: str = "Screening support only; thresholds and pathways require clinician validation."
    assessed_at: datetime = field(default_factory=_utc)


def evaluate_screening(
    *,
    user_id: str,
    raw_answers: dict[int, int | None],
    emergency_symptoms: bool = False,
    now: datetime | None = None,
) -> ScreeningAssessment:
    ts = _utc(now)
    normalized_raw = {q: raw_answers.get(q) for q in range(1, 11)}
    scored = {q: score_epds_item(q, normalized_raw[q]) for q in range(1, 11)}
    answered = [v for v in scored.values() if v is not None]

    # Item 10 scored >= 1 indicates thoughts of self-harm; evaluated independently of total score.
    q10_score = scored[10]
    self_harm_flag = bool(q10_score is not None and q10_score >= 1)
    emergency_psych_flag = bool(emergency_symptoms)

    total_score = sum(answered) if len(answered) == 10 else None

    if emergency_psych_flag or self_harm_flag:
        risk_tier = "urgent_safety_escalation"
        requires_immediate_escalation = True
        helplines = list(TELE_MANAS_NUMBERS)
    elif total_score is not None and total_score >= HIGH_THRESHOLD:
        risk_tier = "high_support_recommended"
        requires_immediate_escalation = False
        helplines = list(TELE_MANAS_NUMBERS)
    elif total_score is not None and total_score >= MODERATE_THRESHOLD:
        risk_tier = "moderate_follow_up"
        requires_immediate_escalation = False
        helplines = list(TELE_MANAS_NUMBERS)
    else:
        risk_tier = "low_or_routine"
        requires_immediate_escalation = False
        helplines = []

    return ScreeningAssessment(
        user_id=user_id,
        answers_by_question=normalized_raw,
        scored_items=scored,
        answered_count=len(answered),
        total_score=total_score,
        self_harm_flag=self_harm_flag,
        emergency_psych_flag=emergency_psych_flag,
        risk_tier=risk_tier,
        requires_immediate_escalation=requires_immediate_escalation,
        helplines=helplines,
        assessed_at=ts,
    )
