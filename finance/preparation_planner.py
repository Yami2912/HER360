from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Any

from evidence_matcher import MatchEvaluationResult
from models_evidence_matching import SchemeRequirement


@dataclass
class ActionCatalogSpec:
    action_key: str
    title: str
    action_type: str
    estimated_days: int
    estimated_cost: float
    evidence_reusable: bool = True
    depends_on: list[str] = field(default_factory=list)


DEFAULT_ACTION_CATALOG: dict[str, ActionCatalogSpec] = {
    "identity_pan": ActionCatalogSpec(
        action_key="identity_pan",
        title="Provide and verify PAN card details",
        action_type="obtain_doc",
        estimated_days=2,
        estimated_cost=0.0,
        evidence_reusable=True,
    ),
    "income_cert": ActionCatalogSpec(
        action_key="income_cert",
        title="Obtain or renew valid family income certificate",
        action_type="obtain_doc",
        estimated_days=10,
        estimated_cost=100.0,
        evidence_reusable=True,
    ),
    "category_cert": ActionCatalogSpec(
        action_key="category_cert",
        title="Obtain or renew category / backward-class certificate",
        action_type="obtain_doc",
        estimated_days=15,
        estimated_cost=100.0,
        evidence_reusable=True,
    ),
    "business_proof": ActionCatalogSpec(
        action_key="business_proof",
        title="Prepare business registration or project/enterprise proof",
        action_type="obtain_doc",
        estimated_days=7,
        estimated_cost=500.0,
        evidence_reusable=True,
        depends_on=["identity_pan"],
    ),
    "bank_proof": ActionCatalogSpec(
        action_key="bank_proof",
        title="Prepare bank account / financial statement proof",
        action_type="obtain_doc",
        estimated_days=3,
        estimated_cost=0.0,
        evidence_reusable=True,
        depends_on=["identity_pan"],
    ),
}


@dataclass
class PlannedTaskItem:
    sequence_order: int
    action_key: str
    action_type: str
    title: str
    target_opportunity_ids: list[int]
    addressed_requirement_codes: list[str]
    depends_on_action_keys: list[str]
    estimated_days: int
    estimated_cost: float
    evidence_reusable: bool
    included_in_constraints: bool
    reason: str
    source_references: list[str]


@dataclass
class PreparationPlanResult:
    planner_strategy: str
    opportunity_ids: list[int]
    tasks: list[PlannedTaskItem]
    total_estimated_days: int
    total_estimated_cost: float
    duplicate_actions_avoided: int
    within_constraints: bool
    summary_notes: list[str]


def _infer_action_key(req: SchemeRequirement) -> str:
    req_type = (req.requirement_type or "").lower()
    if req_type in DEFAULT_ACTION_CATALOG:
        return req_type
    if req_type in {"identity", "pan"}:
        return "identity_pan"
    if req_type in {"income", "income_certificate"}:
        return "income_cert"
    if req_type in {"category", "caste", "backward_class"}:
        return "category_cert"
    if req_type in {"business", "business_registration", "enterprise"}:
        return "business_proof"
    if req_type in {"bank", "bank_account"}:
        return "bank_proof"

    code = (req.requirement_code or "").lower()
    if "pan" in code or "id" in code:
        return "identity_pan"
    if "income" in code:
        return "income_cert"
    if "cat" in code or "obc" in code or "sc" in code or "st" in code or "ews" in code:
        return "category_cert"
    if "bus" in code or "udyam" in code or "msme" in code or "proj" in code:
        return "business_proof"
    if "bank" in code:
        return "bank_proof"
    return f"custom_{req.requirement_code.lower()}"


def _topological_order(
    action_keys: set[str],
    catalog: dict[str, ActionCatalogSpec],
    opportunity_counts: dict[str, int],
) -> list[str]:
    indegree: dict[str, int] = {k: 0 for k in action_keys}
    dependents: dict[str, list[str]] = defaultdict(list)

    for k in action_keys:
        spec = catalog.get(k)
        deps = [d for d in (spec.depends_on if spec else []) if d in action_keys]
        indegree[k] = len(deps)
        for d in deps:
            dependents[d].append(k)

    # Prioritize tasks that unblock more opportunities first
    ready = sorted(
        [k for k, deg in indegree.items() if deg == 0],
        key=lambda k: (-opportunity_counts.get(k, 0), k),
    )
    queue = deque(ready)
    ordered: list[str] = []

    while queue:
        curr = queue.popleft()
        ordered.append(curr)
        newly_ready = []
        for nxt in dependents.get(curr, []):
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                newly_ready.append(nxt)
        if newly_ready:
            newly_ready.sort(key=lambda k: (-opportunity_counts.get(k, 0), k))
            queue.extend(newly_ready)

    # Append any remaining items if a cycle ever occurred
    for k in sorted(action_keys):
        if k not in ordered:
            ordered.append(k)

    return ordered


def build_cross_opportunity_plan(
    requirements: list[SchemeRequirement],
    matches: list[MatchEvaluationResult],
    opportunity_ids: list[int] | None = None,
    available_days: int | None = None,
    available_budget: float | None = None,
    catalog: dict[str, ActionCatalogSpec] | None = None,
) -> PreparationPlanResult:
    catalog = catalog or DEFAULT_ACTION_CATALOG
    req_by_id = {r.id: r for r in requirements}
    selected_opps = (
        list(dict.fromkeys(opportunity_ids))
        if opportunity_ids
        else sorted({m.opportunity_id for m in matches})
    )

    grouped: dict[str, dict[str, Any]] = {}
    raw_actionable_occurrences = 0

    for m in matches:
        if selected_opps and m.opportunity_id not in selected_opps:
            continue
        if m.match_status == "supported":
            continue

        req = req_by_id.get(m.requirement_id)
        if not req:
            continue

        raw_actionable_occurrences += 1
        key = _infer_action_key(req)
        spec = catalog.get(key)

        if key not in grouped:
            grouped[key] = {
                "action_key": key,
                "title": spec.title if spec else f"Address requirement: {req.description}",
                "action_type": (
                    "resolve_conflict"
                    if m.match_status == "inconsistent"
                    else "renew_doc"
                    if m.match_status == "expired"
                    else "manual_review"
                    if m.match_status == "needs_review"
                    else (spec.action_type if spec else "obtain_doc")
                ),
                "estimated_days": spec.estimated_days if spec else 2,
                "estimated_cost": spec.estimated_cost if spec else 0.0,
                "evidence_reusable": spec.evidence_reusable if spec else False,
                "depends_on": list(spec.depends_on) if spec else [],
                "opp_ids": set(),
                "req_codes": [],
                "statuses": set(),
                "sources": set(),
            }

        entry = grouped[key]
        entry["opp_ids"].add(m.opportunity_id)
        if m.requirement_code not in entry["req_codes"]:
            entry["req_codes"].append(m.requirement_code)
        entry["statuses"].add(m.match_status)
        if req.source_reference:
            entry["sources"].add(req.source_reference)

        # Escalate action_type if any occurrence is conflicting or expired
        if m.match_status == "inconsistent":
            entry["action_type"] = "resolve_conflict"
        elif m.match_status == "expired" and entry["action_type"] != "resolve_conflict":
            entry["action_type"] = "renew_doc"

    opp_counts = {k: len(v["opp_ids"]) for k, v in grouped.items()}
    ordered_keys = _topological_order(set(grouped.keys()), catalog, opp_counts)

    tasks: list[PlannedTaskItem] = []
    cumulative_days = 0
    cumulative_cost = 0.0
    within_constraints = True
    notes: list[str] = []

    for idx, key in enumerate(ordered_keys, start=1):
        entry = grouped[key]
        days = entry["estimated_days"]
        cost = entry["estimated_cost"]
        opp_list = sorted(entry["opp_ids"])

        fits_time = available_days is None or (cumulative_days + days) <= available_days
        fits_budget = available_budget is None or (cumulative_cost + cost) <= available_budget
        included = fits_time and fits_budget

        if included:
            cumulative_days += days
            cumulative_cost += cost
        else:
            within_constraints = False
            reasons = []
            if not fits_time:
                reasons.append(f"exceeds available_days ({available_days})")
            if not fits_budget:
                reasons.append(f"exceeds available_budget ({available_budget})")
            notes.append(f"Task '{entry['title']}' deferred/outside constraints: {', '.join(reasons)}.")

        status_text = ", ".join(sorted(entry["statuses"]))
        shared_note = (
            f"Shared across {len(opp_list)} opportunities ({opp_list}); "
            if len(opp_list) > 1
            else ""
        )
        reason = (
            f"{shared_note}Addresses status [{status_text}] for requirements "
            f"{', '.join(entry['req_codes'])}."
        )

        tasks.append(
            PlannedTaskItem(
                sequence_order=idx,
                action_key=key,
                action_type=entry["action_type"],
                title=entry["title"],
                target_opportunity_ids=opp_list,
                addressed_requirement_codes=entry["req_codes"],
                depends_on_action_keys=entry["depends_on"],
                estimated_days=days,
                estimated_cost=cost,
                evidence_reusable=entry["evidence_reusable"],
                included_in_constraints=included,
                reason=reason,
                source_references=sorted(entry["sources"]),
            )
        )

    duplicates_avoided = max(0, raw_actionable_occurrences - len(tasks))
    if duplicates_avoided > 0:
        notes.append(f"Deduplicated {duplicates_avoided} overlapping requirement action(s) across opportunities.")

    return PreparationPlanResult(
        planner_strategy="constraint_priority_v1",
        opportunity_ids=selected_opps,
        tasks=tasks,
        total_estimated_days=cumulative_days,
        total_estimated_cost=cumulative_cost,
        duplicate_actions_avoided=duplicates_avoided,
        within_constraints=within_constraints,
        summary_notes=notes,
    )