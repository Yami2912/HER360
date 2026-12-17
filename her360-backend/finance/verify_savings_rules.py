
from app import app
from models import Opportunity, EligibilityRule

PRODUCTS = [
    "Public Provident Fund",
    "National Savings Certificate",
    "National Savings Recurring Deposit Account",
    "National Savings Time Deposit Account",
    "Post Office Monthly Income Scheme",
]

with app.app_context():
    for name in PRODUCTS:
        opportunity = Opportunity.query.filter_by(name=name).first()

        if not opportunity:
            print(f"NOT FOUND: {name}")
            continue

        rules = EligibilityRule.query.filter_by(
            opportunity_id=opportunity.id,
            rule_group="savings_account_opening"
        ).all()

        print(f"\n{name}")
        print("Rules:", len(rules))

        for rule in rules:
            print(
                rule.attribute_name,
                "|",
                rule.operator,
                "|",
                rule.expected_value
            )

    print("\nVerification completed.")

