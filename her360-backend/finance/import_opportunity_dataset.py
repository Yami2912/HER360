"""Import HER360 Finance Opportunity Dataset v1 into PostgreSQL.

Usage from the project root:
    python import_opportunity_dataset.py data/HER360_Finance_Opportunity_Dataset_v1.csv

Safe to rerun: opportunities are matched by dataset ID/name and source rows by URL.
This importer deliberately does NOT create eligibility rules from summary text.
"""

import argparse
import math
from datetime import date, datetime

import pandas as pd

from app import app
from extensions import db
from models import Opportunity, EligibilityRule, OpportunitySource


# Existing seed names that refer to the same dataset opportunity.
LEGACY_NAME_ALIASES = {
    # Keep the central and Maharashtra implementations separate. Never use
    # the Maharashtra record as a fallback alias for the central scheme.
    "IN-GOV-NBCFDC-NEWSWARNIMA": [
        "New Swarnima Scheme for Women",
    ],
    "IN-MH-SWARNIMA-STATE": [
        "Swarnima Scheme (Maharashtra)",
    ],
    "IN-GOV-MOE-PMVIDYALAXMI": [
        "PM-Vidyalaxmi — Education Loan Portal",
    ],
}

# This Maharashtra-specific listing was historically attached to the central
# NBCFDC record. Remove it only from that central record; it remains attached
# to the Maharashtra Swarnima record in the dataset.
SOURCE_URLS_TO_REMOVE_BY_DATASET_ID = {
    "IN-GOV-NBCFDC-NEWSWARNIMA": {
        "https://www.myscheme.gov.in/schemes/sma",
    },
}

RECORD_KIND_MAP = {
    "individual_scheme": "government_scheme",
    "lender_support_programme": "lender_support_programme",
    "discovery_and_application_portal": "discovery_and_application_portal",
    "savings_product": "savings_product",
    "financial_education_resource": "financial_education_resource",
}


def clean(value):
    """Convert pandas/numpy missing values and scalars to JSON-safe Python values."""
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass

    if hasattr(value, "item"):
        value = value.item()

    if isinstance(value, float) and math.isnan(value):
        return None
    return value


def parse_date(value):
    value = clean(value)
    if not value:
        return None
    return pd.to_datetime(value).date()


def find_opportunity(row):
    dataset_id = str(row["opportunity_id"])
    aliases = LEGACY_NAME_ALIASES.get(dataset_id, [])

    # Prefer a known legacy record before falling back to the current name.
    for alias in aliases:
        obj = Opportunity.query.filter_by(name=alias).first()
        if obj:
            return obj

    # Then match by exact current dataset name.
    return Opportunity.query.filter_by(name=str(row["name"])).first()


def import_dataset(csv_path):
    frame = pd.read_csv(csv_path)
    required = {
        "opportunity_id", "name", "category", "subcategory", "record_type",
        "provider", "geographic_scope", "target_audience", "min_age", "max_age",
        "eligibility_and_benefit_summary", "maximum_amount_inr",
        "interest_rate_text", "application_process", "official_source_url",
        "source_checked_on", "source_status", "missing_or_caution",
    }
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"CSV is missing required columns: {sorted(missing)}")

    inserted = 0
    updated = 0
    sources_added = 0
    sources_updated = 0
    legacy_rules_removed = 0
    obsolete_sources_removed = 0

    with app.app_context():
        for _, row in frame.iterrows():
            dataset_id = str(clean(row["opportunity_id"]))
            name = str(clean(row["name"]))
            record_type = str(clean(row["record_type"]))
            obj = find_opportunity(row)

            details = {
                "dataset_id": dataset_id,
                "dataset_version": "HER360 Finance Opportunity Dataset v1",
                "record_kind": RECORD_KIND_MAP.get(record_type, record_type),
                "record_type": record_type,
                "geographic_scope": clean(row["geographic_scope"]),
                "target_audience": clean(row["target_audience"]),
                "min_age_raw": clean(row["min_age"]),
                "max_age_raw": clean(row["max_age"]),
                "eligibility_and_benefit_summary": clean(
                    row["eligibility_and_benefit_summary"]
                ),
                "maximum_amount_inr": clean(row["maximum_amount_inr"]),
                "interest_rate_text": clean(row["interest_rate_text"]),
                "application_process": clean(row["application_process"]),
                "source_checked_on": str(clean(row["source_checked_on"])),
                "source_status": clean(row["source_status"]),
                "missing_or_caution": clean(row["missing_or_caution"]),
                "eligibility_capture_status": (
                    "not_encoded_pending_rule_level_verification"
                    if record_type in {
                        "individual_scheme", "lender_support_programme",
                        "savings_product"
                    }
                    else "not_applicable_or_scheme_specific"
                ),
            }

            # Preserve the PM-Vidyalaxmi rule-capture status during dataset imports.
            if dataset_id == "IN-GOV-MOE-PMVIDYALAXMI":
                details["eligibility_capture_status"] = (
                    "base_and_subvention_rules_encoded_end_to_end_verification_pending"
                )

            description = clean(row["eligibility_and_benefit_summary"])

            if obj is None:
                obj = Opportunity(
                    name=name,
                    category=str(clean(row["category"])),
                    subcategory=clean(row["subcategory"]),
                    provider=clean(row["provider"]),
                    description=str(description),
                    details=details,
                    active=True,
                    is_demo=False,
                )
                db.session.add(obj)
                db.session.flush()
                inserted += 1
            else:
                obj.name = name
                obj.category = str(clean(row["category"]))
                obj.subcategory = clean(row["subcategory"])
                obj.provider = clean(row["provider"])
                obj.description = str(description)
                obj.details = details
                obj.active = True
                obj.is_demo = False
                updated += 1

            # Preserve the verified central NBCFDC New Swarnima rules.
            # Do not delete eligibility rules during dataset imports.

            # Remove only explicitly identified, misattached legacy sources.
            # Do not remove the same URL from other opportunities.
            obsolete_urls = SOURCE_URLS_TO_REMOVE_BY_DATASET_ID.get(
                dataset_id, set()
            )
            if obsolete_urls:
                obsolete_sources = OpportunitySource.query.filter(
                    OpportunitySource.opportunity_id == obj.id,
                    OpportunitySource.source_url.in_(obsolete_urls),
                ).all()
                for obsolete_source in obsolete_sources:
                    db.session.delete(obsolete_source)
                    obsolete_sources_removed += 1

            source_rows = [
                (
                    clean(row["official_source_url"]),
                    name,
                    clean(row["source_checked_on"]),
                    clean(row["source_status"]),
                )
            ]

            # Optional second official source (for example, a scheme circular).
            if "source_2_url" in frame.columns:
                source_2_url = clean(row.get("source_2_url"))
                if source_2_url:
                    source_rows.append((
                        source_2_url,
                        clean(row.get("source_2_title")) or name,
                        clean(row.get("source_2_checked_on")) or row["source_checked_on"],
                        clean(row.get("source_2_status")) or row["source_status"],
                    ))

            for source_url, source_title, source_checked, source_state in source_rows:
                if not source_url:
                    continue

                source = OpportunitySource.query.filter_by(
                    opportunity_id=obj.id,
                    source_url=str(source_url),
                ).first()

                checked_on = parse_date(source_checked)
                source_status = str(source_state or "needs_verification")
                source_title = str(source_title or name)

                if source is None:
                    db.session.add(
                        OpportunitySource(
                            opportunity_id=obj.id,
                            source_title=source_title,
                            source_url=str(source_url),
                            source_type="official",
                            verified_on=checked_on,
                            status=source_status,
                        )
                    )
                    sources_added += 1
                else:
                    source.source_title = source_title
                    source.source_type = "official"
                    source.verified_on = checked_on
                    source.status = source_status
                    sources_updated += 1

        db.session.commit()

        active_count = Opportunity.query.filter_by(active=True).count()
        print("Dataset import completed.")
        print(f"New opportunities: {inserted}")
        print(f"Updated opportunities: {updated}")
        print(f"New official sources: {sources_added}")
        print(f"Updated official sources: {sources_updated}")
        print(f"Unverified legacy Swarnima rules removed: {legacy_rules_removed}")
        print(f"Misattached legacy sources removed: {obsolete_sources_removed}")
        print(f"Total active opportunities in database: {active_count}")
        print("No new eligibility rules were generated from summary text.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Import HER360 Finance dataset v1.")
    parser.add_argument("csv_path", help="Path to HER360_Finance_Opportunity_Dataset_v1.csv")
    args = parser.parse_args()
    import_dataset(args.csv_path)
