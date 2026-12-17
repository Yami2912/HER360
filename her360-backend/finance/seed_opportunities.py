
"""Seed initial official-source discovery records for HER360 Finance.

Run: python seed_opportunities.py
Safe to rerun: records are matched by opportunity name and source URL.
"""

from datetime import date

from app import app
from extensions import db
from models import Opportunity, EligibilityRule, OpportunitySource


RECORDS = [
    {
        "name": "Swarnima Scheme (Maharashtra)",
        "category": "loan",
        "subcategory": "women_self_employment_loan",
        "provider": "Maharashtra / NBCFDC",
        "description": (
            "Concessional finance for eligible OBC women in Maharashtra "
            "for self-employment. Scheme-specific conditions must be checked."
        ),
        "details": {
            "record_kind": "government_scheme",
            "known_conditions": [
                "OBC category",
                "Maharashtra domicile",
                "age 18–50",
                "household income condition differs by rural/urban residence"
            ],
            "eligibility_capture_status": "partial",
            "caution": (
                "Income conditions and complete documents are not yet encoded; "
                "do not treat a match as final eligibility."
            )
        },
        "rules": [
            ("age", "gte", 18, "Minimum age on myScheme listing"),
            ("age", "lte", 50, "Maximum age on myScheme listing"),
            ("state", "eq", "Maharashtra", "Maharashtra domicile/state scope"),
            ("social_category", "eq", "OBC",
             "OBC condition; this profile field is not yet collected")
        ],
        "source_title": "myScheme — Swarnima",
        "source_url": "https://www.myscheme.gov.in/schemes/sma",
        "source_status": "official_listing_checked_conditions_partially_captured"
    },
    {
        "name": "Women Entrepreneurship Platform — Access to Finance",
        "category": "assistance",
        "subcategory": "women_business_funding_directory",
        "provider": "Women Entrepreneurship Platform, NITI Aayog",
        "description": (
            "Directory for discovering finance, grants and schemes relevant "
            "to women entrepreneurs; this portal is not itself a grant."
        ),
        "details": {
            "record_kind": "discovery_directory",
            "eligibility_capture_status":
                "individual_schemes_require_separate_review",
            "caution": (
                "Verify eligibility and application status on each linked "
                "scheme/provider page."
            )
        },
        "rules": [],
        "source_title": "WEP — Access to Finance",
        "source_url": "https://wep.gov.in/access-finance?slug=funding",
        "source_status":
            "official_directory_checked_individual_schemes_not_individually_verified"
    },
    {
        "name": "JanSamarth — Government Credit-Linked Schemes Portal",
        "category": "loan",
        "subcategory": "government_credit_scheme_discovery",
        "provider": "Government of India",
        "description": (
            "Portal for discovering and applying to credit-linked government "
            "schemes. Eligibility depends on the selected scheme and lender."
        ),
        "details": {
            "record_kind": "discovery_and_application_portal",
            "eligibility_capture_status":
                "scheme_specific_rules_not_yet_captured",
            "caution": (
                "This is a portal, not a single loan product."
            )
        },
        "rules": [],
        "source_title": "JanSamarth Portal",
        "source_url": "https://www.jansamarth.in/",
        "source_status":
            "official_portal_checked_scheme_terms_not_individually_verified"
    },
    {
        "name": "PM-Vidyalaxmi — Education Loan Portal",
        "category": "loan",
        "subcategory": "education_loan_discovery",
        "provider": "Government of India",
        "description": (
            "Education-loan information and application portal. Loan and "
            "benefit conditions must be checked against current official guidelines."
        ),
        "details": {
            "record_kind": "education_loan_portal",
            "eligibility_capture_status":
                "scheme_specific_rules_not_yet_captured",
            "caution": (
                "Portal access does not establish loan approval or "
                "interest-subvention eligibility."
            )
        },
        "rules": [],
        "source_title": "PM-Vidyalaxmi Official Portal",
        "source_url": "https://pmvidyalaxmi.co.in/",
        "source_status":
            "official_portal_checked_current_scheme_rules_to_be_captured"
    },
    {
        "name": "National Savings Institute — Government Small Savings Information",
        "category": "savings",
        "subcategory": "government_savings_information",
        "provider": "National Savings Institute, Government of India",
        "description": (
            "Official information reference for government small-savings "
            "schemes. Individual products have different age, guardian, "
            "deposit and withdrawal conditions."
        ),
        "details": {
            "record_kind": "product_information_directory",
            "eligibility_capture_status":
                "product_specific_rules_not_yet_captured",
            "caution": (
                "This is not one savings product. Create individual product "
                "records only after checking current rules."
            )
        },
        "rules": [],
        "source_title": "National Savings Institute",
        "source_url": "https://www.nsiindia.gov.in/",
        "source_status":
            "official_reference_checked_product_terms_not_yet_captured"
    },
    {
        "name": "SEBI Investor — Understanding the Riskometer",
        "category": "investment_education",
        "subcategory": "risk_education",
        "provider": "Securities and Exchange Board of India",
        "description": (
            "Educational resource explaining mutual-fund risk levels and "
            "the SEBI Riskometer; it does not recommend a particular fund."
        ),
        "details": {
            "record_kind": "financial_education_resource",
            "topics": [
                "risk levels",
                "mutual fund risk disclosure",
                "risk awareness"
            ],
            "eligibility_capture_status": "not_applicable_educational_resource"
        },
        "rules": [],
        "source_title": "SEBI Investor — Understanding the Riskometer",
        "source_url": "https://investor.sebi.gov.in/riskometer.html",
        "source_status": "official_educational_resource_checked"
    },
    {
        "name": "SEBI Investor — Factors to Consider Before Investing",
        "category": "investment_education",
        "subcategory": "investment_basics",
        "provider": "Securities and Exchange Board of India",
        "description": (
            "Educational resource covering goals, investment horizon, "
            "risk appetite, knowledge, safety, returns and liquidity."
        ),
        "details": {
            "record_kind": "financial_education_resource",
            "topics": [
                "financial goals",
                "time horizon",
                "risk appetite",
                "liquidity",
                "risk-return"
            ],
            "eligibility_capture_status": "not_applicable_educational_resource"
        },
        "rules": [],
        "source_title": "SEBI Investor — Factors to Consider Before Investing",
        "source_url": "https://investor.sebi.gov.in/investment-thingsbeforeinv.html",
        "source_status": "official_educational_resource_checked"
    }
]


def seed():
    inserted = 0
    sources_added = 0

    for item in RECORDS:

        # Find or create opportunity
        obj = Opportunity.query.filter_by(
            name=item["name"]
        ).first()

        if obj is None:
            obj = Opportunity(
                name=item["name"],
                category=item["category"],
                subcategory=item["subcategory"],
                provider=item["provider"],
                description=item["description"],
                details=item["details"],
                active=True,
                is_demo=False
            )

            db.session.add(obj)
            db.session.flush()
            inserted += 1

        else:
            obj.category = item["category"]
            obj.subcategory = item["subcategory"]
            obj.provider = item["provider"]
            obj.description = item["description"]
            obj.details = item["details"]
            obj.active = True

        # Add eligibility rules without comparing JSONB in SQL
        for attr, op, expected, note in item["rules"]:

            existing_rules = EligibilityRule.query.filter_by(
                opportunity_id=obj.id,
                attribute_name=attr,
                operator=op
            ).all()

            existing = next(
                (
                    rule for rule in existing_rules
                    if rule.expected_value == expected
                ),
                None
            )

            if existing is None:
                db.session.add(
                    EligibilityRule(
                        opportunity_id=obj.id,
                        attribute_name=attr,
                        operator=op,
                        expected_value=expected,
                        mandatory=True,
                        rule_group="default",
                        source_note=note
                    )
                )

        # Find or create official source record
        source = OpportunitySource.query.filter_by(
            opportunity_id=obj.id,
            source_url=item["source_url"]
        ).first()

        if source is None:
            db.session.add(
                OpportunitySource(
                    opportunity_id=obj.id,
                    source_title=item["source_title"],
                    source_url=item["source_url"],
                    source_type="official",
                    verified_on=date.today(),
                    status=item["source_status"]
                )
            )
            sources_added += 1

        else:
            source.source_title = item["source_title"]
            source.verified_on = date.today()
            source.status = item["source_status"]

    # Save all changes
    db.session.commit()

    print(f"Seed completed. New opportunities: {inserted}")
    print(f"New official-source records: {sources_added}")
    print(
        "Total active opportunities: "
        f"{Opportunity.query.filter_by(active=True).count()}"
    )
    print(
        "Reminder: directory records are not individual "
        "loan/grant/product approvals."
    )


if __name__ == "__main__":
    with app.app_context():
        seed()
