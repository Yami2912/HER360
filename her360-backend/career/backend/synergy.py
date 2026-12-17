from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


class CrossModuleContext(BaseModel):
    stress_level: Optional[Literal["low", "moderate", "high"]] = Field(
        default="low",
        description="Latest wellness flag from HER360 Healthcare module",
    )
    recovery_mode: bool = Field(
        default=False,
        description="True if user is in postpartum, burnout, or medical recovery",
    )
    monthly_upskilling_budget_inr: Optional[int] = Field(
        default=None,
        ge=0,
        description="Available monthly upskilling budget from HER360 Finance module",
    )
    financial_runway_months: Optional[int] = Field(
        default=None,
        ge=0,
        description="Emergency savings runway in months from HER360 Finance module",
    )


def evaluate_career_synergy(
    top_role_title: str,
    onet_soc_code: str,
    requested_weekly_hours: int,
    missing_skills: List[str],
    missing_hot_tech: List[str],
    context: Optional[CrossModuleContext] = None,
) -> Dict[str, Any]:
    """
    Computes deterministic Healthcare (pace) and Finance (budget + runway handoff)
    adaptations for Feature A recommendations.
    """
    ctx = context or CrossModuleContext()

    # 1. Healthcare -> Career: Wellness-Aware Pace Adaptation
    if ctx.recovery_mode or ctx.stress_level == "high":
        pace_mode = "gentle_recovery"
        effective_hours = min(requested_weekly_hours, 5)
        wellness_note = (
            f"Recovery/high-stress signal detected from HER360 Healthcare. "
            f"Roadmap adjusted from {requested_weekly_hours} to a sustainable {effective_hours} hrs/week pace."
        )
    elif ctx.stress_level == "moderate":
        pace_mode = "balanced_pace"
        effective_hours = min(requested_weekly_hours, 8)
        wellness_note = (
            f"Moderate stress signal detected. Weekly study load capped at {effective_hours} hrs/week "
            f"to prevent burnout during career re-entry."
        )
    else:
        pace_mode = "standard_pace"
        effective_hours = requested_weekly_hours
        wellness_note = f"Standard roadmap pace active at {effective_hours} hrs/week."

    # Recalculate estimated roadmap duration using effective_hours
    total_gaps = max(len(missing_skills) + len(missing_hot_tech), 2)
    base_hours_needed = total_gaps * 18
    estimated_weeks = max(4, round(base_hours_needed / max(effective_hours, 1)))

    # 2. Finance <-> Career: Budget-Aware Resource Track & Runway Handoff
    budget = ctx.monthly_upskilling_budget_inr
    runway = ctx.financial_runway_months
    tight_budget = (budget is not None and budget <= 1500) or (
        runway is not None and runway <= 3
    )

    if tight_budget:
        learning_track = "free_first_resources"
        estimated_monthly_cost_inr = 0
        recommended_platforms = [
            "NPTEL / SWAYAM (Free IIT/Govt. Courses)",
            "Skill India Digital Hub",
            "Official Open-Source Documentation & GitHub Portfolio",
        ]
        finance_action = (
            "Preserve emergency runway: use 100% free upskilling tracks and check "
            "women returnship stipends in HER360 Finance."
        )
    else:
        learning_track = "blended_certifications"
        estimated_monthly_cost_inr = min(budget, 2500) if budget is not None else 1500
        recommended_platforms = [
            "NPTEL / Coursera Financial Aid",
            "Industry Micro-Credentials",
            "Capstone Portfolio Deployment",
        ]
        finance_action = (
            f"Allocate INR {estimated_monthly_cost_inr}/month for {estimated_weeks} weeks "
            f"in HER360 Finance upskilling planner."
        )

    return {
        "pace_mode": pace_mode,
        "requested_weekly_hours": requested_weekly_hours,
        "effective_weekly_hours": effective_hours,
        "estimated_duration_weeks": estimated_weeks,
        "wellness_adaptation_note": wellness_note,
        "learning_track": learning_track,
        "recommended_platforms": recommended_platforms,
        "finance_handoff": {
            "target_module": "finance",
            "target_role": top_role_title,
            "onet_soc_code": onet_soc_code,
            "estimated_weeks": estimated_weeks,
            "skill_gaps_count": len(missing_skills),
            "hot_tech_gaps_count": len(missing_hot_tech),
            "estimated_monthly_cost_inr": estimated_monthly_cost_inr,
            "suggested_finance_action": finance_action,
        },
    }


def evaluate_rights_synergy(matched_provisions: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    """
    Generates cross-module action cards for Feature B based on retrieved statutory acts.
    """
    actions: List[Dict[str, str]] = []
    seen_targets = set()

    for item in matched_provisions:
        act_text = f"{item.get('act_name', '')} {item.get('category', '')}".lower()

        if ("maternity" in act_text or "social security" in act_text) and "finance" not in seen_targets:
            seen_targets.add("finance")
            actions.append(
                {
                    "target_module": "finance",
                    "action_title": "Plan Maternity Leave Cashflow & Childcare Runway",
                    "reason": "Maternity Benefit provisions retrieved. Model 26-week paid leave income and post-return childcare expenses in HER360 Finance.",
                    "route_hint": "/finance/maternity-planner",
                }
            )

        if ("sexual harassment" in act_text or "posh" in act_text) and "healthcare" not in seen_targets:
            seen_targets.add("healthcare")
            actions.append(
                {
                    "target_module": "healthcare",
                    "action_title": "Confidential Stress & Mental Wellness Support",
                    "reason": "Workplace safety/POSH provision retrieved. Access confidential stress recovery check-ins in HER360 Healthcare.",
                    "route_hint": "/healthcare/wellness-checkin",
                }
            )

    return actions