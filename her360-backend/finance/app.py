import math
import models_documents  # noqa: F401
import models_evidence_matching
import models_planner
from document_intelligence import TextOcrRuleExtractor
from routes_documents import documents_bp
from routes_readiness import readiness_bp
from flask import Flask, jsonify, request

from config import Config
from extensions import db
from models import WomanProfile, Opportunity
from eligibility import evaluate_eligibility
from recommendation import RelevanceRanker
from savings_suitability import assess_savings_suitability


INFORMATION_RECORD_KINDS = {
    "discovery_directory",
    "application_and_discovery_portal",
    "discovery_and_discovery_portal",
    "discovery_and_application_portal",
    "education_loan_portal",
    "product_information_directory",
    "financial_education_resource",
}

PAUSED_ELIGIBILITY_STATUSES = {
    "paused_pending_confirmation_of_fy_2026_27_continuation"
}


PROFILE_ENUMS = {
    "account_holder_type": {
        "single_adult",
        "joint_adults",
        "minor_self",
        "minor_guardian",
    },
    "liquidity_need": {
        "low",
        "limited",
        "medium",
        "high",
    },
    "saving_pattern_preference": {
        "monthly",
        "lump_sum",
        "flexible",
    },
    "residence_area": {
        "rural",
        "urban",
    },
    "business_sector": {
    "manufacturing",
    "trading",
    "services",
    "allied_agriculture",
    },
    "course_category": {
    "technical_professional",
    "other",
    },
}

PROFILE_BOOLEAN_FIELDS = {
    "existing_ppf_account",
    "guardian_assistance_available",
    "minor_self_operated",
    "institution_is_qhei",
    "previous_tarun_repaid",
    "eligible_for_other_govt_scholarship_or_interest_subvention",
    "receiving_other_scholarship_or_interest_subvention",
    "has_business_plan",
    "institution_csis_approved",
    "education_loan_under_iba_model_scheme",
    "backward_class_certificate_available",
}

PROFILE_NUMERIC_FIELDS = {
    "monthly_savings_capacity",
    "planned_lump_sum_amount",
    "investment_horizon_years",
    "annual_family_income",
    "project_cost",
    "requested_loan",
    "education_loan_amount",
}

PROFILE_TEXT_FIELDS = {
    "residency_status",
    "guardian_residency_status",
    "social_category",
    "domicile_state",
    "education_level",
    "business_status",
    "business_type",
    "admission_mode",
}


def normalize_profile_preferences(preferences):
    """Normalize values used in exact eligibility comparisons."""

    normalized = dict(preferences)

    fields = {
        "social_category": {
            "obc": "OBC",
            "sc": "SC",
            "st": "ST",
            "general": "General",
            "ews": "EWS",
        },
        "domicile_state": {},
        "admission_mode": {
            "merit": "merit",
            "open_competitive_exam": "open_competitive_exam",
            "management_quota": "management_quota",
        },
    }

    for field, known_values in fields.items():
        value = normalized.get(field)

        if isinstance(value, str):
            cleaned = value.strip()

            if not cleaned:
                normalized[field] = None
                continue

            key = cleaned.lower().replace("-", "_").replace(" ", "_")

            if field == "domicile_state":
                normalized[field] = cleaned.title()
            else:
                normalized[field] = known_values.get(key, cleaned)

    return normalized


def validate_profile_preferences(preferences):
    """Validate supplied profile values without requiring optional fields."""

    for field, allowed_values in PROFILE_ENUMS.items():
        value = preferences.get(field)

        if value is not None and value not in allowed_values:
            return (
                f"{field} must be one of: "
                f"{', '.join(sorted(allowed_values))}"
            )

    for field in PROFILE_BOOLEAN_FIELDS:
        value = preferences.get(field)

        if value is not None and not isinstance(value, bool):
            return f"{field} must be true or false"

    for field in PROFILE_NUMERIC_FIELDS:
        value = preferences.get(field)

        if value is not None:
            if isinstance(value, bool):
                return f"{field} must be a non-negative number"

            try:
                number = float(value)
            except (TypeError, ValueError):
                return f"{field} must be a non-negative number"

            if not math.isfinite(number) or number < 0:
                return f"{field} must be a non-negative number"

    for field in PROFILE_TEXT_FIELDS:
        value = preferences.get(field)

        if value is not None:
            if not isinstance(value, str):
                return f"{field} must be text"

            preferences[field] = value.strip() or None

    tenure = preferences.get("selected_td_tenure_years")

    if tenure is not None:
        if isinstance(tenure, bool):
            return "TD tenure must be 1, 2, 3 or 5 years"

        try:
            tenure_number = float(tenure)
        except (TypeError, ValueError):
            return "TD tenure must be 1, 2, 3 or 5 years"

        if tenure_number not in {1, 2, 3, 5}:
            return "TD tenure must be 1, 2, 3 or 5 years"

    joint_count = preferences.get("joint_holder_count")

    if joint_count is not None:
        if isinstance(joint_count, bool):
            return "Joint holder count must be 2 or 3"

        try:
            count = int(joint_count)
        except (TypeError, ValueError):
            return "Joint holder count must be 2 or 3"

        if str(joint_count).strip() not in {
            str(count),
            str(float(count)),
        }:
            return "Joint holder count must be a whole number"

        if count not in {2, 3}:
            return "Joint holder count must be 2 or 3"
    requested_loan = preferences.get("requested_loan")

    if requested_loan not in (None, ""):
        if isinstance(requested_loan, bool):
            return "Requested loan must be a valid number"

        try:
            requested_loan = float(requested_loan)
        except (TypeError, ValueError):
            return "Requested loan must be a valid number"

        if not math.isfinite(requested_loan):
            return "Requested loan must be a valid number"

        if (
            not requested_loan.is_integer()
            or requested_loan < 1
            or requested_loan > 2000000
        ):
            return (
                "Requested loan must be a whole number "
                "between 1 and 2000000"
            )

    return None

# These fields are stored inside the existing preferences JSONB column.
PROFILE_ATTRIBUTES = [
    "residency_status",
    "guardian_assistance_available",
    "guardian_residency_status",
    "minor_self_operated",
    "account_holder_type",
    "joint_holder_count",
    "existing_ppf_account",
    "monthly_savings_capacity",
    "liquidity_need",
    "investment_horizon_years",
    "selected_td_tenure_years",
    "planned_lump_sum_amount",
    "saving_pattern_preference",
    "residence_area",
    "social_category",
    "domicile_state",
    "annual_family_income",
    "education_level",
    "institution_is_qhei",
    "business_status",
    "business_type",
    "has_business_plan",
    "project_cost",
    "business_sector",
    "admission_mode",
    "requested_loan",
    "previous_tarun_repaid",
    "education_loan_amount",
    "eligible_for_other_govt_scholarship_or_interest_subvention",
    "receiving_other_scholarship_or_interest_subvention",
    "course_category",
    "institution_csis_approved",
    "education_loan_under_iba_model_scheme",
    "backward_class_certificate_available",
    ]


def create_app():

    app = Flask(__name__)
    app.config.from_object(Config)
    app.config.setdefault("DOCUMENT_EXTRACTOR", TextOcrRuleExtractor())
    db.init_app(app)
    app.register_blueprint(documents_bp)
    app.register_blueprint(readiness_bp)

    ranker = RelevanceRanker(app.config["MODEL_PATH"])

    @app.get("/health")
    def health():

        return jsonify({
            "status": "ok",
            "service": "HER360 Finance API"
        })

    @app.post("/api/profiles")
    def create_profile():

        data = request.get_json(silent=True) or {}

        preferences = data.get("preferences", {})

        if not isinstance(preferences, dict):
            return jsonify({
                "error": "Preferences must be a JSON object"
            }), 400

        preferences = normalize_profile_preferences(preferences)

        preference_error = validate_profile_preferences(preferences)

        if preference_error:
            return jsonify({
                "error": preference_error
            }), 400

        try:
            raw_age = data["age"]
            if isinstance(raw_age, bool):
                raise ValueError
            age = float(raw_age)
            if not age.is_integer():
                raise ValueError
            age = int(age)
        except KeyError:
            return jsonify({
                "error": "A valid age is required"
            }), 400

        except (TypeError, ValueError):
            return jsonify({
                "error": "Age must be a whole number"
            }), 400
        if not 16 <= age <= 40:
            return jsonify({
                "error": "Pilot scope is ages 16-40"
            }), 400

        financial_goals = data.get("financial_goals", [])

        if not isinstance(financial_goals, list):
            return jsonify({
                "error": "Financial goals must be a JSON array"
            }), 400

        profile = WomanProfile(
            profile_name=data.get("profile_name", "Demo profile"),
            age=age,
            state=data.get("state"),
            employment_status=data.get("employment_status"),
            monthly_income_range=data.get("monthly_income_range"),
            financial_goals=financial_goals,
            preferences=preferences
        )

        db.session.add(profile)
        db.session.commit()

        return jsonify({
            "profile_id": profile.id,
            "message": "Profile created"
        }), 201


    @app.get("/api/opportunities")
    def list_opportunities():

        rows = Opportunity.query.filter_by(
        active=True
    ).order_by(
        Opportunity.category,
        Opportunity.name
    ).all()

        opportunities = []

        for o in rows:
            details = o.details or {}
            record_kind = details.get("record_kind")

            coverage_status = (
                details.get("eligibility_capture_status") or "unreviewed"
            ).strip().lower()

            if coverage_status in PAUSED_ELIGIBILITY_STATUSES:
                availability_status = "paused_pending_confirmation"

            elif (
                o.category == "investment_education"
                or record_kind in INFORMATION_RECORD_KINDS
                or record_kind == "lender_support_programme"
            ):
                availability_status = "information_resource"

            else:
                availability_status = "available_for_screening"

            opportunities.append({
                "id": o.id,
                "name": o.name,
                "category": o.category,
                "provider": o.provider,
                "description": o.description,
                "record_kind": record_kind,
                "is_demo": o.is_demo,
                "availability_status": availability_status,
                "eligibility_capture_status": coverage_status
            })

        return jsonify(opportunities)


    @app.get("/api/recommendations/<int:profile_id>")
    def get_recommendations(profile_id):

        p = db.session.get(WomanProfile, profile_id)

        if not p:
            return jsonify({
                "error": "Profile not found"
            }), 404

        preferences = p.preferences or {}

        profile = {
            "age": p.age,
            "state": p.state,
            "employment_status": p.employment_status,
            "monthly_income_range": p.monthly_income_range,
            "financial_goals": p.financial_goals or [],
            "preferences": preferences
        }

        # Extract additional eligibility and suitability attributes.
        for attribute in PROFILE_ATTRIBUTES:
            profile[attribute] = preferences.get(attribute)

        eligible = []
        verification = []
        information_resources = []
        rejected = []
        paused_opportunities = []

        opportunities = Opportunity.query.filter_by(
            active=True
        ).all()

        for o in opportunities:

            details = o.details or {}
            record_kind = details.get("record_kind")

            item = {
                "opportunity_id": o.id,
                "name": o.name,
                "category": o.category,
                "provider": o.provider,
                "record_kind": record_kind,
                "is_demo": o.is_demo
            }

            coverage_status = (
            details.get("eligibility_capture_status") or "unreviewed"
            ).strip().lower()

            # Handle programmes awaiting continuation confirmation.
            if coverage_status in PAUSED_ELIGIBILITY_STATUSES:

                item["eligibility"] = "not_screened_paused"
                item["availability_status"] = (
                    "paused_pending_confirmation"
                )
                item["status_note"] = (
                    "Current programme continuation must be verified "
                    "before eligibility screening."
                )

                paused_opportunities.append(item)
                continue

            # Information resources are not financial approvals.
            if (
                o.category == "investment_education"
                or record_kind in INFORMATION_RECORD_KINDS
            ):

                item["eligibility"] = (
                    "not_applicable_information_resource"
                )

                ranking = ranker.evaluate(profile, o)

                item["relevance_score"] = ranking["score"]
                item["relevance_reasons"] = ranking["reasons"]
                item["missing_relevance_information"] = (
                    ranking["missing_information"]
                )

                information_resources.append(item)
                continue

            # Assess savings suitability separately from eligibility.

            # Lender-side guarantee programmes are not direct borrower loans.
            if record_kind == "lender_support_programme":

                item["eligibility"] = (
                    "not_applicable_information_resource"
                )
                item["resource_type"] = "lender_support"
                item["eligibility_coverage_status"] = (
                    "not_applicable_lender_support"
                )

                item["benefit_summary"] = details.get(
                    "eligibility_and_benefit_summary"
                )

                item["status_note"] = details.get(
                    "missing_or_caution",
                    "The guarantee supports eligible lending institutions. "
                    "It does not guarantee loan approval for the applicant."
                )

                item["application_process"] = details.get(
                    "application_process"
                )

                ranking = ranker.evaluate(profile, o)

                item["relevance_score"] = ranking["score"]
                item["relevance_reasons"] = ranking["reasons"]
                item["missing_relevance_information"] = (
                    ranking["missing_information"]
                )

                information_resources.append(item)
                continue

            if o.category == "savings":

                item["suitability"] = assess_savings_suitability(
                    o.name,
                    profile
                )

            # Keep benefit-specific rules separate from base loan eligibility.
            benefit_rule_groups = {
                "interest_subvention_3pct",
                "full_interest_subvention",
            }

            screening_rules = [
                rule for rule in o.rules
                if rule.rule_group not in benefit_rule_groups
            ]

            # Evaluate base scheme eligibility only.
            result = evaluate_eligibility(profile, screening_rules)

            mandatory_rules = [
                rule for rule in screening_rules if rule.mandatory
            ]

            preliminary_match = (
                bool(mandatory_rules)
                and result.status == "eligible"
            )

            # Known mandatory failures remain meaningful,
            # even when overall rule coverage is incomplete.
            if result.failed:

                result.status = "ineligible"

            # A passing subset of rules cannot establish eligibility.
            elif coverage_status != "complete":

                result.status = "needs_verification"

                result.unknown.append({
                    "attribute": "eligibility_coverage",
                    "operator": "eq",
                    "expected": "complete",
                    "actual": coverage_status,
                    "source_note": (
                        "Eligibility rule coverage is incomplete "
                        "or has not been fully verified."
                    )
                })

            # Complete coverage must also contain mandatory rules.
            elif not mandatory_rules:

                result.status = "needs_verification"

                result.unknown.append({
                    "attribute": "eligibility_rules",
                    "operator": "configured",
                    "expected": (
                        "At least one verified mandatory rule"
                    ),
                    "actual": None,
                    "source_note": (
                        "No mandatory eligibility rules are configured."
                    )
                })

            # Evaluate each interest benefit independently.
            benefit_configurations = [
                (
                    "interest_subvention_3pct",
                    "interest_subvention_3pct",
                    "potential_match_subject_to_annual_selection",
                    (
                        "A maximum of one lakh students can receive the "
                        "3% interest-subvention benefit annually. Selection "
                        "depends on applicable scheme priorities and "
                        "available allocation. A profile match does not "
                        "guarantee selection."
                    )
                ),
                (
                    "full_interest_subvention",
                    "full_interest_subvention",
                    "potential_match_subject_to_csis_verification",
                    (
                        "Potential PM-USP CSIS match. Verify the current "
                        "eligible course and institution requirements, "
                        "supporting income documents and applicable "
                        "scheme conditions before treating the benefit "
                        "as confirmed."
                    )
                ),
            ]

            for response_key, group_name, success_status, note in (
                benefit_configurations
            ):

                benefit_rules = [
                    rule for rule in o.rules
                    if (
                        rule.mandatory
                        and rule.rule_group == group_name
                    )
                ]

                if not benefit_rules:
                    continue

                benefit_result = evaluate_eligibility(
                    profile,
                    benefit_rules
                )

                benefit_preliminary_match = (
                    preliminary_match
                    and benefit_result.status == "eligible"
                )

                if result.failed or benefit_result.failed:
                    benefit_status = "ineligible"

                elif result.unknown or benefit_result.unknown:
                    benefit_status = "needs_verification"

                else:
                    benefit_status = success_status

                item[response_key] = {
                    "status": benefit_status,
                    "preliminary_match": benefit_preliminary_match,
                    "base_loan_preliminary_match": preliminary_match,
                    "passed_rules": benefit_result.passed,
                    "failed_rules": benefit_result.failed,
                    "unknown_rules": benefit_result.unknown,
                    "selection_note": note,
                    "other_scheme_note": (
                        "This is a preliminary profile-based assessment. "
                        "Verify the applicable scheme rules and supporting "
                        "documents with the official authority or lender."
                    )
                }

            # Calculate relevance independently of eligibility.
            ranking = ranker.evaluate(profile, o)

            item.update({
                "eligibility": result.status,
                "preliminary_match": preliminary_match,
                "eligibility_coverage_status": coverage_status,
                "passed_rules": result.passed,
                "failed_rules": result.failed,
                "unknown_rules": result.unknown,
                "relevance_score": ranking["score"],
                "relevance_reasons": ranking["reasons"],
                "missing_relevance_information": (
                    ranking["missing_information"]
                 )
            })

            if result.status == "eligible":

                eligible.append(item)

            elif result.status == "needs_verification":

                verification.append(item)

            else:

                rejected.append(item)

        # Relevance is primary; suitability breaks ties.
        def recommendation_sort_key(item):

            suitability = item.get("suitability") or {}

            ranking_score = suitability.get("ranking_score")

            if ranking_score is None:
                ranking_score = -1

            return (
                item["relevance_score"],
                ranking_score
            )

        eligible.sort(
            key=recommendation_sort_key,
            reverse=True
        )

        verification.sort(
            key=recommendation_sort_key,
            reverse=True
        )

        information_resources.sort(
            key=lambda item: item["relevance_score"],
            reverse=True
        )

        # Return the complete recommendation response.
        return jsonify({
            "profile_id": p.id,
            "eligible": eligible,
            "needs_verification": verification,
            "information_resources": information_resources,
            "paused_opportunities": paused_opportunities,
            "excluded_ineligible": rejected,
            "excluded_ineligible_count": len(rejected)
        })

    return app


app = create_app()


if __name__ == "__main__":
    app.run(debug=True)

