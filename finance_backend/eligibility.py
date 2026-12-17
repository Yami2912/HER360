
from dataclasses import dataclass


@dataclass
class EligibilityResult:
    status: str
    passed: list
    failed: list
    unknown: list


def evaluate_any_route_detail(profile, expected):
    """
    Evaluate alternative eligibility routes.

    Returns:
        result=True/False/None
        matched_route=name of the first fully passing route
        failed_routes=list of definitively failed routes
        unknown_routes=list of routes with unknown conditions
    """

    if not isinstance(expected, dict):
        return {
            "result": None,
            "matched_route": None,
            "failed_routes": [],
            "unknown_routes": []
        }

    routes = expected.get("routes")

    if not isinstance(routes, list) or not routes:
        return {
            "result": None,
            "matched_route": None,
            "failed_routes": [],
            "unknown_routes": []
        }

    has_unknown_route = False
    failed_routes = []
    unknown_routes = []

    for index, route in enumerate(routes):
        route_name = (
            route.get("name", f"route_{index + 1}")
            if isinstance(route, dict)
            else f"route_{index + 1}"
        )

        if not isinstance(route, dict):
            has_unknown_route = True
            unknown_routes.append(route_name)
            continue

        conditions = route.get("conditions")

        if not isinstance(conditions, list) or not conditions:
            has_unknown_route = True
            unknown_routes.append(route_name)
            continue

        route_failed = False
        route_has_unknown = False

        for condition in conditions:
            if not isinstance(condition, dict):
                route_has_unknown = True
                continue

            attribute = condition.get("attribute")
            operator = condition.get("operator")

            if not attribute or not operator:
                route_has_unknown = True
                continue

            actual = profile.get(attribute)

            result = compare(
                actual,
                operator,
                condition.get("value"),
                profile
            )

            if result is False:
                route_failed = True
                break

            if result is None:
                route_has_unknown = True

        # A definite failure overrides unknown conditions.
        if route_failed:
            failed_routes.append(route_name)
            continue

        if route_has_unknown:
            has_unknown_route = True
            unknown_routes.append(route_name)
            continue

        # Every condition in this route passed.
        return {
            "result": True,
            "matched_route": route_name,
            "failed_routes": failed_routes,
            "unknown_routes": unknown_routes
        }

    return {
        "result": None if has_unknown_route else False,
        "matched_route": None,
        "failed_routes": failed_routes,
        "unknown_routes": unknown_routes
    }


def evaluate_any_route(profile, expected):
    """
    Backward-compatible interface.

    True  - at least one route passes
    False - all routes definitively fail
    None  - no route passes and at least one is unknown
    """

    detail = evaluate_any_route_detail(profile, expected)
    return detail["result"]


def compare(actual, operator, expected, profile=None):

    if operator == "any_route":
        return evaluate_any_route(profile or {}, expected)

    if actual is None:
        return None

    if isinstance(actual, str) and not actual.strip():
        return None

    try:
        if operator == "eq":
            return actual == expected

        elif operator == "ne":
            return actual != expected

        elif operator == "in":
            return actual in expected

        elif operator == "not_in":
            return actual not in expected

        elif operator == "gte":
            return float(actual) >= float(expected)

        elif operator == "lte":
            return float(actual) <= float(expected)

        elif operator == "lt":
            return float(actual) < float(expected)
       
        elif operator == "gt":
            return float(actual) > float(expected) 
        
        elif operator == "exists":
            return True

        elif operator == "lt_by":
            if not isinstance(expected, dict) or profile is None:
                return None

            context_value = profile.get(expected.get("attribute"))
            thresholds = expected.get("values", {})

            if context_value is None or context_value not in thresholds:
                return None

            return float(actual) < float(thresholds[context_value])

    except (TypeError, ValueError, KeyError):
        return None

    raise ValueError(f"Unsupported operator: {operator}")


def evaluate_eligibility(profile, rules):

    passed, failed, unknown = [], [], []

    for rule in rules:

        if not rule.mandatory:
            continue

        actual = profile.get(rule.attribute_name)
        route_detail = None

        if rule.operator == "any_route":
            route_detail = evaluate_any_route_detail(
                profile,
                rule.expected_value
            )
            result = route_detail["result"]

            if result is True:
                actual = route_detail["matched_route"]
        else:
            result = compare(
                actual,
                rule.operator,
                rule.expected_value,
                profile
            )

        item = {
            "attribute": rule.attribute_name,
            "operator": rule.operator,
            "expected": rule.expected_value,
            "actual": actual,
            "source_note": rule.source_note
        }

        if route_detail is not None:
            item["matched_route"] = route_detail["matched_route"]
            item["route_evaluation"] = {
                "failed_routes": route_detail["failed_routes"],
                "unknown_routes": route_detail["unknown_routes"]
            }

        if result is True:
            passed.append(item)

        elif result is False:
            failed.append(item)

        else:
            unknown.append(item)

    status = (
        "ineligible" if failed
        else "needs_verification" if unknown
        else "eligible"
    )

    return EligibilityResult(status, passed, failed, unknown)
