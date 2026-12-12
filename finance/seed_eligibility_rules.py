"""Idempotent source-backed eligibility rule seeder.

Run from project root:
    python seed_eligibility_rules.py
"""

from app import app
from extensions import db
from models import Opportunity, EligibilityRule


DEA_SOURCE = (
    "Department of Economic Affairs, Ministry of Finance, "
    "Government of India, Gazette of India, 12-12-2019. "
    "https://dea.gov.in/files/budget_division_documents/all_rules.pdf "
    "(checked 2026-11-28)"
)


# Existing loan and assistance rules - preserved.
RULES = {
    "New Swarnima Scheme for Women (NBCFDC)": [
        (
            "social_category",
            "eq",
            "OBC",
            "NBCFDC New Swarnima: applicant must belong to "
            "Backward Classes notified by Central or State Government. "
            "The OBC profile value is a preliminary classification; "
            "caste-list and certificate verification is required. "
            "https://www.nbcfdc.gov.in/nbcfdc/web/en/loan-scheme-description"
        ),
        (
            "backward_class_certificate_available",
            "eq",
            True,
            "Applicant must provide a valid Backward Class/OBC certificate "
            "issued by the competent authority. Verify the certificate and "
            "notified caste list with the authorised Channel Partner."
        ),
        (
            "annual_family_income",
            "lte",
            300000,
            "NBCFDC New Swarnima: annual family income up to "
            "Rs. 3,00,000 as stated on the current official scheme "
            "page. PIB release dated 19-12-2023 uses 'less than' "
            "Rs. 3,00,000; confirm the applicable interpretation "
            "with the authorised Channel Partner. "
            "https://www.nbcfdc.gov.in/nbcfdc/web/en/loan-scheme-description"
            " | https://www.pib.gov.in/PressReleasePage.aspx?PRID=1988145"
        ),
        (
            "requested_loan",
            "lte",
            200000,
            "NBCFDC New Swarnima: maximum loan amount Rs. 2,00,000 "
            "per beneficiary. "
            "https://www.nbcfdc.gov.in/nbcfdc/web/en/loan-scheme-description"
        ),
    ],

    "Swarnima Scheme (Maharashtra)": [
        (
            "swarnima_income_route",
            "any_route",
            {
                "routes": [
                    {
                        "name": "rural",
                        "conditions": [
                            {
                                "attribute": "residence_area",
                                "operator": "eq",
                                "value": "rural"
                            },
                            {
                                "attribute": "annual_family_income",
                                "operator": "lte",
                                "value": 98000
                            }
                        ]
                    },
                    {
                        "name": "urban",
                        "conditions": [
                            {
                                "attribute": "residence_area",
                                "operator": "eq",
                                "value": "urban"
                            },
                            {
                                "attribute": "annual_family_income",
                                "operator": "lte",
                                "value": 120000
                            }
                        ]
                    }
                ]
            },
            "Maharashtra Swarnima official myScheme eligibility: "
            "annual family income up to Rs. 98,000 rural and "
            "Rs. 1,20,000 urban. "
            "https://www.myscheme.gov.in/schemes/sma "
            "(checked 2026-12-04)"
        ),
    ],

    "Pradhan Mantri MUDRA Yojana": [
        (
            "business_sector",
            "in",
            ["manufacturing", "trading", "services", "allied_agriculture"],
            "DFS PMMY official guidelines: eligible income-generating "
            "activities include manufacturing, trading, services and "
            "allied agriculture."
        ),
        (
            "has_business_plan",
            "eq",
            True,
            "PIB PMMY clarification dated 14-03-2026: an individual "
            "must have a business plan for a small business enterprise. "
            "https://pib.gov.in/"
        ),
        (
            "mudra_loan_route",
            "any_route",
            {
                "routes": [
                    {
                        "name": "Shishu",
                        "conditions": [
                            {
                                "attribute": "requested_loan",
                                "operator": "lte",
                                "value": 50000
                            }
                        ]
                    },
                    {
                        "name": "Kishor",
                        "conditions": [
                            {
                                "attribute": "requested_loan",
                                "operator": "gt",
                                "value": 50000
                            },
                            {
                                "attribute": "requested_loan",
                                "operator": "lte",
                                "value": 500000
                            }
                        ]
                    },
                    {
                        "name": "Tarun",
                        "conditions": [
                            {
                                "attribute": "requested_loan",
                                "operator": "gt",
                                "value": 500000
                            },
                            {
                                "attribute": "requested_loan",
                                "operator": "lte",
                                "value": 1000000
                            }
                        ]
                    },
                    {
                        "name": "Tarun Plus",
                        "conditions": [
                            {
                                "attribute": "requested_loan",
                                "operator": "gt",
                                "value": 1000000
                            },
                            {
                                "attribute": "requested_loan",
                                "operator": "lte",
                                "value": 2000000
                            },
                            {
                                "attribute": "previous_tarun_repaid",
                                "operator": "eq",
                                "value": True
                            }
                        ]
                    }
                ]
            },
            "DFS PMMY official guidelines: loan categories and Tarun Plus "
            "repayment condition. https://financialservices.gov.in/"
            "pradhan-mantri-mudra-yojana-pmmy"
        ),
    ],

    "Pradhan Mantri Vidyalaxmi Scheme": [
        (
            "institution_is_qhei",
            "eq",
            True,
            "PM-Vidyalaxmi guidelines require admission to a designated QHEI in "
            "India. Verify the current QHEI list. "
            "https://pmvidyalaxmi.co.in/AboutScheme.aspx"
        ),
        (
            "admission_mode",
            "in",
            ["merit", "open_competitive_exam"],
            "PM-Vidyalaxmi guidelines require merit/open competitive admission; "
            "management quota is excluded. "
            "https://pmvidyalaxmi.co.in/AboutScheme.aspx"
        ),
    ],
}


# Common routes for NSC, RD, TD and MIS.
# Account-holder type is explicitly selected in profile preferences.
STANDARD_SAVINGS_ROUTES = {
    "routes": [
        {
            "name": "adult_joint",
            "conditions": [
                {"attribute": "age", "operator": "gte", "value": 18},
                {
                    "attribute": "account_holder_type",
                    "operator": "eq",
                    "value": "joint_adults"
                },
                {
                    "attribute": "joint_holder_count",
                    "operator": "gte",
                    "value": 2
                },
                {
                    "attribute": "joint_holder_count",
                    "operator": "lte",
                    "value": 3
                }
            ]
        },
        {
            "name": "adult_self",
            "conditions": [
                {"attribute": "age", "operator": "gte", "value": 18},
                {
                    "attribute": "account_holder_type",
                    "operator": "eq",
                    "value": "single_adult"
                }
            ]
        },
        {
            "name": "minor_self",
            "conditions": [
                {"attribute": "age", "operator": "gte", "value": 10},
                {"attribute": "age", "operator": "lt", "value": 18},
                {
                    "attribute": "account_holder_type",
                    "operator": "eq",
                    "value": "minor_self"
                }
            ]
        },
        {
            "name": "minor_guardian",
            "conditions": [
                {"attribute": "age", "operator": "lt", "value": 18},
                {
                    "attribute": "account_holder_type",
                    "operator": "eq",
                    "value": "minor_guardian"
                },
                {
                    "attribute": "guardian_assistance_available",
                    "operator": "eq",
                    "value": True
                }
            ]
        }
    ]
}


# PPF permits adult individual accounts and guardian-operated
# accounts for minors. Joint and minor self-operated routes are excluded.
PPF_ACCOUNT_ROUTES = {
    "routes": [
        {
            "name": "adult_self",
            "conditions": [
                {"attribute": "age", "operator": "gte", "value": 18},
                {
                    "attribute": "account_holder_type",
                    "operator": "eq",
                    "value": "single_adult"
                }
            ]
        },
        {
            "name": "minor_guardian",
            "conditions": [
                {"attribute": "age", "operator": "lt", "value": 18},
                {
                    "attribute": "account_holder_type",
                    "operator": "eq",
                    "value": "minor_guardian"
                },
                {
                    "attribute": "guardian_assistance_available",
                    "operator": "eq",
                    "value": True
                }
            ]
        }
    ]
}


# Product names include fallbacks in case the database uses a shorter label.
SAVINGS_RULES = {
    "Public Provident Fund": {
        "names": [
            "Public Provident Fund",
            "PPF",
            "Public Provident Fund (PPF)"
        ],
        "route": PPF_ACCOUNT_ROUTES,
        "notes": (
            "PPF Scheme, 2019, paragraph 3: an individual may open their "
            "own account or one account on behalf of each minor they "
            "are guardian of. Only one account may be opened in a minor's "
            "name by any guardian. Joint accounts are not permitted. "
            + DEA_SOURCE
        ),
        "additional_rules": [
            (
                "existing_ppf_account",
                "eq",
                False,
                "PPF Scheme, 2019, paragraph 3: only one PPF account is "
                "permitted for the intended account holder. This field must "
                "refer to an account in the profile person's own name, "
                "not the guardian's separate account. "
                + DEA_SOURCE
            )
        ]
    },

    "National Savings Certificate": {
        "names": [
            "National Savings Certificate",
            "NSC",
            "National Savings Certificate (NSC)"
        ],
        "route": STANDARD_SAVINGS_ROUTES,
        "notes": (
            "National Savings Certificates (VIII Issue) Scheme, 2019, "
            "paragraph 3: single-holder account may be opened by an adult, "
            "a guardian on behalf of a minor, or a minor aged 10 or above. "
            "Joint A and Joint B accounts are permitted for up to three "
            "adults. " + DEA_SOURCE
        ),
        "additional_rules": []
    },

    "National Savings Recurring Deposit Account": {
        "names": [
            "National Savings Recurring Deposit Account",
            "Post Office RD",
            "Post Office Recurring Deposit",
            "National Savings RD"
        ],
        "route": STANDARD_SAVINGS_ROUTES,
        "notes": (
            "National Savings Recurring Deposit Scheme, 2019, paragraph 3: "
            "account may be opened by a single adult, up to three adults "
            "jointly, a guardian on behalf of a minor, or a minor aged "
            "10 or above in their own name. " + DEA_SOURCE
        ),
        "additional_rules": []
    },

    "National Savings Time Deposit Account": {
        "names": [
            "National Savings Time Deposit Account",
            "Post Office TD",
            "Post Office Time Deposit",
            "National Savings TD"
        ],
        "route": STANDARD_SAVINGS_ROUTES,
        "notes": (
            "National Savings Time Deposit Scheme, 2019, paragraph 4: "
            "account may be opened by a single adult, up to three adults "
            "jointly, a minor aged 10 or above, or a guardian on behalf "
            "of a minor. The available tenures are 1, 2, 3 and 5 years. "
            + DEA_SOURCE
        ),
        "additional_rules": []
    },

    "Post Office Monthly Income Scheme": {
        "names": [
            "Post Office Monthly Income Scheme",
            "Post Office MIS",
            "National Savings Monthly Income Account",
            "Monthly Income Scheme"
        ],
        "route": STANDARD_SAVINGS_ROUTES,
        "notes": (
            "National Savings (Monthly Income Account) Scheme, 2019, "
            "paragraph 3: account may be opened by a single adult, up to "
            "three adults jointly, a minor aged 10 or above, or a guardian "
            "on behalf of a minor. " + DEA_SOURCE
        ),
        "additional_rules": []
    }
}


BENEFIT_RULES = {
    "Pradhan Mantri Vidyalaxmi Scheme": {
        "interest_subvention_3pct": [
            (
                "annual_family_income",
                "lte",
                800000,
                "PM-Vidyalaxmi 3% interest subvention: annual family "
                "income up to Rs. 8 lakh. "
                "https://pmvidyalaxmi.co.in/PublicFaq.aspx"
            ),
            (
    "education_loan_amount",
     "lte",
    1000000,
    "PM-Vidyalaxmi 3% interest subvention applies to eligible "
    "education loans up to Rs. 10 lakh. "
    "https://pmvidyalaxmi.co.in/PublicFaq.aspx"
),
            (
                "receiving_other_scholarship_or_interest_subvention",
                "eq",
                False,
                "PM-Vidyalaxmi 3% interest subvention: verify that the "
                "student is not receiving another government scholarship, "
                "interest subvention or fee reimbursement. "
                "https://pmvidyalaxmi.co.in/PublicFaq.aspx"
            ),
            (
                "not_eligible_for_csis_full_subvention",
                "any_route",
                {
                    "routes": [
                        {
                            "name": "Income above CSIS threshold",
                            "conditions": [
                                {
                                    "attribute": "annual_family_income",
                                    "operator": "gt",
                                    "value": 450000
                                }
                            ]
                        },
                        {
                            "name": "Course is not technical or professional",
                            "conditions": [
                                {
                                    "attribute": "course_category",
                                    "operator": "eq",
                                    "value": "other"
                                }
                            ]
                        },
                        {
                            "name": "Institution or course is not CSIS approved",
                            "conditions": [
                                {
                                    "attribute": "institution_csis_approved",
                                    "operator": "eq",
                                    "value": False
                                }
                            ]
                        }
                    ]
                },
                "PM-Vidyalaxmi 3% benefit is screened separately from "
                "PM-USP CSIS. Students meeting the full CSIS route must "
                "be assessed under the full interest-subvention benefit "
                "instead. Missing course or institution information "
                "requires verification. "
                "https://www.education.gov.in/"
            ),
        ],

        "full_interest_subvention": [
            (
                "annual_family_income",
                "lte",
                450000,
                "PM-USP CSIS: annual family income must not exceed "
                "Rs. 4.5 lakh. "
                "https://www.education.gov.in/"
            ),
            (
                "course_category",
                "eq",
                "technical_professional",
                "PM-USP CSIS applies to eligible technical and "
                "professional degree courses. "
                "https://www.education.gov.in/"
            ),
            (
                "institution_csis_approved",
                "eq",
                True,
                "PM-USP CSIS: institution/course must satisfy the "
                "applicable accreditation and approval requirements. "
                "https://www.education.gov.in/"
            ),
            (
                "education_loan_under_iba_model_scheme",
                "eq",
                True,
                "PM-USP CSIS requires an education loan availed under "
                "the Indian Banks' Association Model Education Loan "
                "Scheme. Verify with the financing bank. "
                "https://www.education.gov.in/sites/upload_files/"
                "mhrd/files/document-reports/pncftis2.pdf"
            ),
            (
                "education_loan_amount",
                "lte",
                1000000,
                "PM-USP CSIS full interest subvention applies to "
                "eligible education loans up to Rs. 10 lakh. "
                "https://www.education.gov.in/"
            ),
            (
                "receiving_other_scholarship_or_interest_subvention",
                "eq",
                False,
                "Verify that the student is not receiving another "
                "government scholarship, interest subvention or "
                "fee reimbursement under applicable conditions. "
                "https://www.education.gov.in/"
            ),
        ],
    }
}


def find_opportunity(name):
    obj = Opportunity.query.filter_by(name=name).first()
    if obj:
        return obj

    aliases = {
        "Pradhan Mantri Vidyalaxmi Scheme":
            ["PM-Vidyalaxmi — Education Loan Portal"]
    }

    for alias in aliases.get(name, []):
        obj = Opportunity.query.filter_by(name=alias).first()
        if obj:
            return obj

    return None


def find_savings_opportunity(names):
    for name in names:
        obj = Opportunity.query.filter_by(name=name).first()
        if obj:
            return obj
    return None


def already_exists(
    opportunity_id,
    attribute,
    operator,
    expected,
    group=None
):
    query = EligibilityRule.query.filter_by(
        opportunity_id=opportunity_id,
        attribute_name=attribute,
        operator=operator
    )

    if group is not None:
        query = query.filter_by(rule_group=group)

    rules = query.all()

    return any(rule.expected_value == expected for rule in rules)


def add_rule(opportunity, attribute, operator, expected, note, group):
    existing_rules = EligibilityRule.query.filter_by(
        opportunity_id=opportunity.id,
        attribute_name=attribute,
        operator=operator,
        rule_group=group
).all()

    if existing_rules:
        changed = False

        # Update existing rules instead of leaving outdated routes behind.
        for rule in existing_rules:
            if (
                rule.expected_value != expected
                or rule.source_note != note
                or rule.rule_group != group
                or rule.mandatory is not True
            ):
                rule.expected_value = expected
                rule.source_note = note
                rule.rule_group = group
                rule.mandatory = True
                changed = True

        return changed

    db.session.add(EligibilityRule(
        opportunity_id=opportunity.id,
        attribute_name=attribute,
        operator=operator,
        expected_value=expected,
        mandatory=True,
        rule_group=group,
        source_note=note
    ))

    return True


def seed():
    loan_added = 0
    benefit_added = 0
    savings_added = 0

    with app.app_context():

        # Seed existing loan and assistance rules.
        for name, rules in RULES.items():
            opportunity = find_opportunity(name)

            if opportunity is None:
                print("WARNING: opportunity not found:", name)
                continue

            for attribute, operator, expected, note in rules:
                if add_rule(
                    opportunity,
                    attribute,
                    operator,
                    expected,
                    note,
                    "loan_eligibility"
                ):
                    loan_added += 1

        
        # Seed savings account-opening rules.
        for product_name, config in SAVINGS_RULES.items():
            opportunity = find_savings_opportunity(config["names"])

            if opportunity is None:
                print(
                    "WARNING: savings opportunity not found:",
                    product_name,
                    "| Tried:",
                    config["names"]
                )
                continue

            added = add_rule(
                opportunity,
                "account_opening_route",
                "any_route",
                config["route"],
                config["notes"],
                "savings_account_opening"
            )

            if added:
                savings_added += 1

            for attribute, operator, expected, note in config[
                "additional_rules"
            ]:
                if add_rule(
                    opportunity,
                    attribute,
                    operator,
                    expected,
                    note,
                    "savings_account_opening"
                ):
                    savings_added += 1

        # Seed separate benefit-specific rules.
        for name, benefit_groups in BENEFIT_RULES.items():
            opportunity = find_opportunity(name)

            if opportunity is None:
                print("WARNING: benefit opportunity not found:", name)
                continue

            for group_name, rules in benefit_groups.items():
                for attribute, operator, expected, note in rules:
                    if add_rule(
                        opportunity,
                        attribute,
                        operator,
                        expected,
                        note,
                        group_name
                    ):
                        benefit_added += 1


        # Keep PMEGP out of automatic eligibility until FY 2026-27
        # continuation is confirmed by a current official notification.
        pmegp = Opportunity.query.filter_by(
            name="Prime Minister's Employment Generation Programme"
        ).first()

        if pmegp:
            details = dict(pmegp.details or {})
            details["eligibility_capture_status"] = (
                "paused_pending_confirmation_of_fy_2026_27_continuation"
            )
            details["eligibility_caution"] = (
                "The Maharashtra MSME page lists the programme period "
                "ending 31-03-2026. Verify a current extension before "
                "automatic screening."
            )
            pmegp.details = details

        db.session.commit()

        print("\nEligibility rule seeding completed.")
        print("New loan/assistance rules:", loan_added)
        print("New benefit-specific rules:", benefit_added)
        print("New savings rules:", savings_added)
        print("PMEGP remains pending current validity confirmation.")

if __name__ == "__main__":
    seed() 