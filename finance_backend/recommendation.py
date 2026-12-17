
CATEGORY_GOALS = {
    "loan": {"borrow_or_fund"},
    "assistance": {"financial_support"},
    "savings": {"save_money"},
    "investment_education": {"learn_investing"},
}

BUSINESS_SUBCATEGORIES = {
    "women_backward_class_self_employment",
    "micro_enterprise_business_credit",
    "credit_linked_subsidy_new_microenterprise",
    "credit_guarantee_for_mse_lending",
    "women_business_funding_directory",
    "government_credit_scheme_discovery",
}

# Only request business information where it can reasonably
# improve relevance for that type of opportunity.
BUSINESS_RELEVANCE_REQUIREMENTS = {
    "women_backward_class_self_employment": {
        "business_sector",
    },
    "micro_enterprise_business_credit": {
        "business_sector",
        "business_status",
    },
    "credit_linked_subsidy_new_microenterprise": {
        "business_sector",
        "business_status",
    },
    "credit_guarantee_for_mse_lending": {
        "business_sector",
        "business_status",
    },
    # General directory: business information is optional.
    "women_business_funding_directory": set(),

    # General discovery portal: no mandatory relevance questions.
    "government_credit_scheme_discovery": set(),
}

EDUCATION_SUBCATEGORIES = {
    "higher_education_loan_interest_subvention",
    "scholarship_discovery_application",
    "maharashtra_scholarship_discovery",
}

SAVINGS_SUBCATEGORIES = {
    "long_term_government_savings",
    "recurring_deposit",
    "fixed_term_deposit",
    "monthly_income_deposit",
    "fixed_term_savings_certificate",
    "government_savings_information",
}

INVESTMENT_SUBCATEGORIES = {
    "mutual_fund_risk_education",
    "financial_literacy_goal_risk_liquidity",
    "investor_rights_and_grievances",
}


def normalize_value(value):
    """Normalize profile values for consistent comparisons."""

    if value is None:
        return ""

    return str(value).strip().lower().replace("-", "_").replace(" ", "_")


class RelevanceRanker:
    """
    Explainable profile-to-opportunity relevance scoring.

    Scores are ranking indicators, not probabilities.

    Eligibility and savings suitability are evaluated separately.
    """

    def __init__(self, model_path=None):
        self.model_path = model_path

    def evaluate(self, profile, opportunity):

        goals = set(profile.get("financial_goals") or [])
        preferences = profile.get("preferences") or {}

        category = normalize_value(opportunity.category)
        subcategory = normalize_value(opportunity.subcategory)
        name = normalize_value(opportunity.name)

        score = 0.0
        reasons = []
        missing = []

        # 1. Financial goal matching
        expected_goals = CATEGORY_GOALS.get(category, set())

        if goals.intersection(expected_goals):
            score += 0.40
            reasons.append(
                "Matches your selected financial goal."
            )

        elif (
            category == "loan"
            and "financial_support" in goals
        ):
            score += 0.25
            reasons.append(
                "May support your broader financial-support goal."
            )

        # 2. Business relevance
        business_intent = bool(
            goals.intersection({"borrow_or_fund", "financial_support"})
        )

        if (
            subcategory in BUSINESS_SUBCATEGORIES
            and business_intent
        ):

            required_fields = BUSINESS_RELEVANCE_REQUIREMENTS.get(
                subcategory,
                set()
            )

            for field in sorted(required_fields):

                 value = preferences.get(field)

                 if value:
                    score += 0.10
                    reasons.append(
                        f"Your {field.replace('_', ' ')} information "
                        "helps assess business-opportunity relevance."
                     )
                 else:
                    missing.append(field)

        employment = normalize_value(
            profile.get("employment_status")
        )

        if employment == "self_employed":
            score += 0.10
            reasons.append(
                "Your self-employed status is relevant."
            )

        # 3. Education relevance
        if (
            subcategory in EDUCATION_SUBCATEGORIES
            or "vidyalaxmi" in name
            or "scholarship" in name
        ):

            employment = normalize_value(
                profile.get("employment_status")
            )

            if employment == "student":
                score += 0.15
                reasons.append(
                    "Your student status is relevant to education support."
                )

            education_level = preferences.get("education_level")

            if education_level:
                score += 0.10
                reasons.append(
                    "Your education-level information helps assess relevance."
                )
            else:
                missing.append("education_level")

            if (
                "financial_support" in goals
                or "education" in goals
            ):
                score += 0.10
                reasons.append(
                    "Related to education or financial assistance."
                )

        # 4. Savings relevance
        if (
            category == "savings"
            or subcategory in SAVINGS_SUBCATEGORIES
        ):
            if "save_money" in goals:
                reasons.append(
                    "This product relates to your savings goal."
                )

        # 5. Investment education relevance
        if (
            category == "investment_education"
            or subcategory in INVESTMENT_SUBCATEGORIES
        ):
            if "learn_investing" in goals:
                reasons.append(
                    "Supports your investment-learning goal."
                )

        # 6. Geographic relevance
        geographic_scope = normalize_value(
            (opportunity.details or {}).get("geographic_scope")
        )

        state = normalize_value(profile.get("state"))

        if "maharashtra" in geographic_scope:

            if state in {"maharashtra", "mh"}:
                score += 0.10
                reasons.append(
                    "The opportunity covers your state."
                )

            elif state:
                reasons.append(
                    "This opportunity is specific to Maharashtra."
                )

            else:
                missing.append("state")

        elif "india" in geographic_scope:
            reasons.append(
                "The opportunity has national geographic coverage."
            )

        # 7. Missing information explanation
        if missing:
            reasons.append(
                "More profile information could improve relevance assessment."
            )

        if not reasons:
            reasons.append(
                "No strong profile-to-opportunity match was identified yet."
            )

        score = max(0.0, min(score, 1.0))

        return {
            "score": round(score, 4),
            "reasons": reasons,
            "missing_information": sorted(set(missing))
        }

    def score(self, profile, opportunity):
        return self.evaluate(profile, opportunity)["score"]
