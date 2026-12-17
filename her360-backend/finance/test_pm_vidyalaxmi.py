
from app import app, db
from models import Opportunity
from eligibility import evaluate_eligibility


BENEFIT_GROUPS = {
    "3%": "interest_subvention_3pct",
    "CSIS": "full_interest_subvention",
}

CASES = [
    (
        "CSIS: income 4L, technical, approved",
        {
            "annual_family_income": 400000,
            "course_category": "technical_professional",
            "institution_csis_approved": True,
            "education_loan_under_iba_model_scheme": True,
            "education_loan_amount": 800000,
            "receiving_other_scholarship_or_interest_subvention": False,
        },
        "ineligible",
        "eligible",
    ),
    (
        "Income 4L, other course",
        {
            "annual_family_income": 400000,
            "course_category": "other",
            "institution_csis_approved": False,
            "education_loan_amount": 800000,
            "receiving_other_scholarship_or_interest_subvention": False,
        },
        "eligible",
        "ineligible",
    ),
    (
        "Income 5L, technical course",
        {
            "annual_family_income": 500000,
            "course_category": "technical_professional",
            "institution_csis_approved": True,
            "education_loan_under_iba_model_scheme": True,
            "education_loan_amount": 800000,
            "receiving_other_scholarship_or_interest_subvention": False,
        },
        "eligible",
        "ineligible",
    ),
    (
        "CSIS approval missing",
        {
            "annual_family_income": 400000,
            "course_category": "technical_professional",
            "education_loan_amount": 800000,
            "receiving_other_scholarship_or_interest_subvention": False,
        },
        "needs_verification",
        "needs_verification",
    ),
    (
        "Loan exceeds 10L",
        {
            "annual_family_income": 400000,
            "course_category": "technical_professional",
            "institution_csis_approved": True,
            "education_loan_amount": 1000001,
            "receiving_other_scholarship_or_interest_subvention": False,
        },
        "ineligible",
        "ineligible",
    ),
    (
        "Other government benefit received",
        {
            "annual_family_income": 400000,
            "course_category": "technical_professional",
            "institution_csis_approved": True,
            "education_loan_under_iba_model_scheme": True,
            "education_loan_amount": 800000,
            "receiving_other_scholarship_or_interest_subvention": True,
        },
        "ineligible",
        "ineligible",
    ),
    (
        "Boundary: income exactly 4.5L, approved",
        {
            "annual_family_income": 450000,
            "course_category": "technical_professional",
            "institution_csis_approved": True,
            "education_loan_under_iba_model_scheme": True,
            "education_loan_amount": 1000000,
            "receiving_other_scholarship_or_interest_subvention": False,
        },
        "ineligible",
        "eligible",
    ),
    (
        "IBA Model Loan condition is false",
        {
            "annual_family_income": 400000,
            "course_category": "technical_professional",
            "institution_csis_approved": True,
            "education_loan_under_iba_model_scheme": False,
            "education_loan_amount": 800000,
            "receiving_other_scholarship_or_interest_subvention": False,
        },
        "ineligible",
        "ineligible",
    ),
    (
        "IBA Model Loan condition missing",
        {
            "annual_family_income": 400000,
            "course_category": "technical_professional",
            "institution_csis_approved": True,
            "education_loan_amount": 800000,
            "receiving_other_scholarship_or_interest_subvention": False,
        },
        "ineligible",
        "needs_verification",
    ),
    (
        "Boundary: income exactly 4.5L, not approved",
        {
            "annual_family_income": 450000,
            "course_category": "technical_professional",
            "institution_csis_approved": False,
            "education_loan_amount": 1000000,
            "receiving_other_scholarship_or_interest_subvention": False,
        },
        "eligible",
        "ineligible",
    ),
]


def run_tests():
    passed = 0

    with app.app_context():
        opportunity = Opportunity.query.filter_by(
            name="Pradhan Mantri Vidyalaxmi Scheme"
        ).first()

        if opportunity is None:
            print("ERROR: PM-Vidyalaxmi opportunity not found.")
            return

        for name, profile_data, expected_3pct, expected_csis in CASES:
            print(f"\nTEST: {name}")

            actual = {}

            for benefit_name, group_name in BENEFIT_GROUPS.items():
                rules = [
                    rule for rule in opportunity.rules
                    if rule.mandatory and rule.rule_group == group_name
                ]

                result = evaluate_eligibility(profile_data, rules)
                actual[benefit_name] = result.status

            print(
                f"3%: {actual['3%']} | Expected: {expected_3pct}"
            )
            print(
                f"CSIS: {actual['CSIS']} | Expected: {expected_csis}"
            )

            if (
                actual["3%"] == expected_3pct
                and actual["CSIS"] == expected_csis
            ):
                print("RESULT: PASS")
                passed += 1
            else:
                print("RESULT: FAIL")

    print(f"\nTOTAL: {passed} / {len(CASES)} passed")


if __name__ == "__main__":
    run_tests()
