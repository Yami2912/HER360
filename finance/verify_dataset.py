
from app import app
from models import Opportunity, EligibilityRule, OpportunitySource

with app.app_context():
    records = Opportunity.query.filter_by(active=True).order_by(
        Opportunity.name
    ).all()

    print("\nTOTAL ACTIVE OPPORTUNITIES:", len(records))
    print("-" * 90)

    for item in records:
        print(f"\nID: {item.id}")
        print("Name:", item.name)
        print("Category:", item.category)
        print("Record type:", item.details.get("record_type"))
        print("Record kind:", item.details.get("record_kind"))
        print("Eligibility rules:", len(item.rules))
        print("Sources:", len(item.sources))

        for source in item.sources:
            print("  Source:", source.source_url)
            print("  Status:", source.status)
