import json

from app import app
from models import Opportunity, OpportunitySource, EligibilityRule

with app.app_context():
    opportunities = (
        Opportunity.query
        .filter_by(active=True)
        .order_by(Opportunity.id)
        .all()
    )

    audit_data = []

    for opportunity in opportunities:
        sources = (
            OpportunitySource.query
            .filter_by(opportunity_id=opportunity.id)
            .order_by(OpportunitySource.id)
            .all()
        )

        rules = (
            EligibilityRule.query
            .filter_by(opportunity_id=opportunity.id)
            .order_by(EligibilityRule.id)
            .all()
        )

        audit_data.append({
            "opportunity": {
                "id": opportunity.id,
                "name": opportunity.name,
                "category": opportunity.category,
                "subcategory": opportunity.subcategory,
                "provider": opportunity.provider,
                "description": opportunity.description,
                "details": opportunity.details,
                "active": opportunity.active,
                "is_demo": opportunity.is_demo
            },
            "sources": [
                {
                    "id": source.id,
                    "title": source.source_title,
                    "url": source.source_url,
                    "type": source.source_type,
                    "verified_on": source.verified_on.isoformat()
                        if source.verified_on else None,
                    "status": source.status
                }
                for source in sources
            ],
            "eligibility_rules": [
                {
                    "id": rule.id,
                    "attribute": rule.attribute_name,
                    "operator": rule.operator,
                    "expected_value": rule.expected_value,
                    "mandatory": rule.mandatory,
                    "rule_group": rule.rule_group,
                    "source_note": rule.source_note
                }
                for rule in rules
            ]
        })

    output = {
        "total_opportunities": len(audit_data),
        "opportunities": audit_data
    }

    with open("catalogue_audit.json", "w", encoding="utf-8") as file:
        json.dump(output, file, indent=2, ensure_ascii=False, default=str)

    print("Catalogue audit exported successfully.")
    print("Total active opportunities:", len(audit_data))
    print("Output file: catalogue_audit.json")

    for item in audit_data:
        print(
            f'{item["opportunity"]["id"]}. '
            f'{item["opportunity"]["name"]} | '
            f'Sources: {len(item["sources"])} | '
            f'Rules: {len(item["eligibility_rules"])}'
        )
