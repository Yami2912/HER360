from app import create_app
from extensions import db
from models import Opportunity
from models_evidence_matching import SchemeRequirement


SAMPLE_REQUIREMENTS_BY_OPPORTUNITY = {
    "New Swarnima Scheme for Women (NBCFDC)": [
        {
            "requirement_code": "REQ_PAN_IDENTITY",
            "requirement_type": "identity",
            "description": "Applicant identity proof (PAN card) for loan/assistance processing.",
            "mandatory": True,
            "accepted_doc_types": ["pan_card"],
            "alternative_doc_types": [],
            "validation_spec": {"required_fields": ["pan_number"]},
            "source_reference": "NBCFDC New Swarnima Scheme Guidelines",
            "confidence_status": "confirmed",
        },
        {
            "requirement_code": "REQ_BACKWARD_CLASS_CERT",
            "requirement_type": "category",
            "description": "Valid backward-class / category certificate as applicable to scheme rules.",
            "mandatory": True,
            "accepted_doc_types": ["category_certificate"],
            "alternative_doc_types": [],
            "validation_spec": {"required_fields": []},
            "source_reference": "NBCFDC New Swarnima Scheme Guidelines",
            "confidence_status": "confirmed",
        },
        {
            "requirement_code": "REQ_FAMILY_INCOME_PROOF",
            "requirement_type": "income",
            "description": "Income verification / certificate supporting family income eligibility.",
            "mandatory": True,
            "accepted_doc_types": ["income_certificate"],
            "alternative_doc_types": [],
            "validation_spec": {"required_fields": []},
            "source_reference": "NBCFDC New Swarnima Scheme Guidelines",
            "confidence_status": "confirmed",
        },
    ],
    "Pradhan Mantri MUDRA Yojana": [
        {
            "requirement_code": "REQ_PAN_IDENTITY",
            "requirement_type": "identity",
            "description": "Applicant identity proof (PAN card).",
            "mandatory": True,
            "accepted_doc_types": ["pan_card"],
            "alternative_doc_types": [],
            "validation_spec": {"required_fields": ["pan_number"]},
            "source_reference": "PMMY / Mudra Portal Guidelines",
            "confidence_status": "confirmed",
        },
        {
            "requirement_code": "REQ_BUSINESS_PROOF",
            "requirement_type": "business",
            "description": "Micro-enterprise / business registration or activity proof.",
            "mandatory": True,
            "accepted_doc_types": ["business_registration"],
            "alternative_doc_types": [],
            "validation_spec": {"required_fields": []},
            "source_reference": "PMMY / Mudra Portal Guidelines",
            "confidence_status": "confirmed",
        },
    ],
    "Prime Minister's Employment Generation Programme": [
        {
            "requirement_code": "REQ_PAN_IDENTITY",
            "requirement_type": "identity",
            "description": "Applicant identity proof (PAN card).",
            "mandatory": True,
            "accepted_doc_types": ["pan_card"],
            "alternative_doc_types": [],
            "validation_spec": {"required_fields": ["pan_number"]},
            "source_reference": "PMEGP / KVIC Guidelines",
            "confidence_status": "confirmed",
        },
        {
            "requirement_code": "REQ_BUSINESS_PLAN_PROOF",
            "requirement_type": "business",
            "description": "Enterprise / project details and supporting registration proof.",
            "mandatory": True,
            "accepted_doc_types": ["business_registration"],
            "alternative_doc_types": [],
            "validation_spec": {"required_fields": []},
            "source_reference": "PMEGP / KVIC Guidelines",
            "confidence_status": "confirmed",
        },
    ],
    "Swarnima Scheme (Maharashtra)": [
        {
            "requirement_code": "REQ_CATEGORY_CERT_MH",
            "requirement_type": "category",
            "description": "Eligible OBC / backward-class certificate.",
            "mandatory": True,
            "accepted_doc_types": ["category_certificate"],
            "alternative_doc_types": [],
            "validation_spec": {"required_fields": []},
            "source_reference": "Maharashtra Swarnima Scheme Details",
            "confidence_status": "confirmed",
        },
        {
            "requirement_code": "REQ_INCOME_PROOF_MH",
            "requirement_type": "income",
            "description": "Income certificate / supporting income record.",
            "mandatory": True,
            "accepted_doc_types": ["income_certificate"],
            "alternative_doc_types": [],
            "validation_spec": {"required_fields": []},
            "source_reference": "Maharashtra Swarnima Scheme Details",
            "confidence_status": "confirmed",
        },
    ],
}


def seed_requirements() -> int:
    app = create_app()
    inserted = 0

    with app.app_context():
        db.create_all()
        opps = {o.name: o for o in Opportunity.query.filter_by(active=True).all()}

        for opp_name, req_list in SAMPLE_REQUIREMENTS_BY_OPPORTUNITY.items():
            opp = opps.get(opp_name)
            if not opp:
                continue

            existing_codes = {
                r.requirement_code
                for r in SchemeRequirement.query.filter_by(opportunity_id=opp.id).all()
            }

            for item in req_list:
                if item["requirement_code"] in existing_codes:
                    continue
                db.session.add(
                    SchemeRequirement(
                        opportunity_id=opp.id,
                        requirement_code=item["requirement_code"],
                        requirement_type=item["requirement_type"],
                        description=item["description"],
                        mandatory=item["mandatory"],
                        accepted_doc_types=item["accepted_doc_types"],
                        alternative_doc_types=item["alternative_doc_types"],
                        validation_spec=item["validation_spec"],
                        source_reference=item["source_reference"],
                        confidence_status=item["confidence_status"],
                    )
                )
                inserted += 1

        db.session.commit()
        total = SchemeRequirement.query.count()
        print(f"Inserted {inserted} new SchemeRequirement row(s). Total in DB: {total}")

    return inserted


if __name__ == "__main__":
    seed_requirements()