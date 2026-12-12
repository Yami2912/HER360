
from eligibility import compare


routes = {
    "routes": [
        {
            "name": "adult_self",
            "conditions": [
                {"attribute": "age", "operator": "gte", "value": 18}
            ]
        },
        {
            "name": "minor_guardian",
            "conditions": [
                {"attribute": "age", "operator": "lt", "value": 18},
                {
                    "attribute": "account_holder_type",
                    "operator": "eq",
                    "value": "guardian"
                }
            ]
        }
    ]
}


# Adult route passes
assert compare(
    None, "any_route", routes,
    {"age": 25, "account_holder_type": "self"}
) is True

# Minor with guardian route passes
assert compare(
    None, "any_route", routes,
    {"age": 16, "account_holder_type": "guardian"}
) is True

# Minor with no guardian information: unknown
assert compare(
    None, "any_route", routes,
    {"age": 16}
) is None

# Adult age condition fails, but minor route also fails
assert compare(
    None, "any_route", routes,
    {"age": 15, "account_holder_type": "self"}
) is False

print("All savings route tests passed.")
