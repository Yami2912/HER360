
import unittest

from eligibility import evaluate_any_route_detail


STANDARD_ROUTES = {
    "routes": [
        {
            "name": "adult_joint",
            "conditions": [
                {"attribute": "age", "operator": "gte", "value": 18},
                {"attribute": "account_holder_type", "operator": "eq",
                 "value": "joint_adults"},
                {"attribute": "joint_holder_count", "operator": "gte",
                 "value": 2},
                {"attribute": "joint_holder_count", "operator": "lte",
                 "value": 3}
            ]
        },
        {
            "name": "adult_self",
            "conditions": [
                {"attribute": "age", "operator": "gte", "value": 18},
                {"attribute": "account_holder_type", "operator": "eq",
                 "value": "single_adult"}
            ]
        },
        {
            "name": "minor_self",
            "conditions": [
                {"attribute": "age", "operator": "gte", "value": 10},
                {"attribute": "age", "operator": "lt", "value": 18},
                {"attribute": "account_holder_type", "operator": "eq",
                 "value": "minor_self"}
            ]
        },
        {
            "name": "minor_guardian",
            "conditions": [
                {"attribute": "age", "operator": "lt", "value": 18},
                {"attribute": "account_holder_type", "operator": "eq",
                 "value": "minor_guardian"},
                {"attribute": "guardian_assistance_available",
                 "operator": "eq", "value": True}
            ]
        }
    ]
}

PPF_ROUTES = {
    "routes": [
        {
            "name": "adult_self",
            "conditions": [
                {"attribute": "age", "operator": "gte", "value": 18},
                {"attribute": "account_holder_type", "operator": "eq",
                 "value": "single_adult"}
            ]
        },
        {
            "name": "minor_guardian",
            "conditions": [
                {"attribute": "age", "operator": "lt", "value": 18},
                {"attribute": "account_holder_type", "operator": "eq",
                 "value": "minor_guardian"},
                {"attribute": "guardian_assistance_available",
                 "operator": "eq", "value": True}
            ]
        }
    ]
}


class TestSavingsAccountRoutes(unittest.TestCase):

    def check_route(self, profile, routes, expected, expected_route=None):
        result = evaluate_any_route_detail(profile, routes)

        self.assertIs(result["result"], expected)
        self.assertEqual(result["matched_route"], expected_route)

    def test_adult_individual(self):
        self.check_route(
            {"age": 25, "account_holder_type": "single_adult"},
            STANDARD_ROUTES, True, "adult_self"
        )

    def test_adult_joint_two_holders(self):
        self.check_route(
            {
                "age": 25,
                "account_holder_type": "joint_adults",
                "joint_holder_count": 2
            },
            STANDARD_ROUTES, True, "adult_joint"
        )

    def test_adult_joint_three_holders(self):
        self.check_route(
            {
                "age": 25,
                "account_holder_type": "joint_adults",
                "joint_holder_count": 3
            },
            STANDARD_ROUTES, True, "adult_joint"
        )

    def test_joint_account_one_holder(self):
        self.check_route(
            {
                "age": 25,
                "account_holder_type": "joint_adults",
                "joint_holder_count": 1
            },
            STANDARD_ROUTES, False
        )

    def test_joint_account_four_holders(self):
        self.check_route(
            {
                "age": 25,
                "account_holder_type": "joint_adults",
                "joint_holder_count": 4
            },
            STANDARD_ROUTES, False
        )

    def test_minor_self_operated(self):
        self.check_route(
            {"age": 15, "account_holder_type": "minor_self"},
            STANDARD_ROUTES, True, "minor_self"
        )

    def test_minor_with_guardian(self):
        self.check_route(
            {
                "age": 15,
                "account_holder_type": "minor_guardian",
                "guardian_assistance_available": True
            },
            STANDARD_ROUTES, True, "minor_guardian"
        )

    def test_minor_guardian_information_missing(self):
        self.check_route(
            {"age": 15, "account_holder_type": "minor_guardian"},
            STANDARD_ROUTES, None
        )

    def test_missing_account_holder_type(self):
        self.check_route(
            {"age": 25}, STANDARD_ROUTES, None
        )

    def test_ppf_individual_adult(self):
        self.check_route(
            {"age": 25, "account_holder_type": "single_adult"},
            PPF_ROUTES, True, "adult_self"
        )

    def test_ppf_joint_account_prohibited(self):
        self.check_route(
            {
                "age": 25,
                "account_holder_type": "joint_adults",
                "joint_holder_count": 2
            },
            PPF_ROUTES, False
        )

    def test_ppf_minor_self_operation_prohibited(self):
        self.check_route(
            {"age": 15, "account_holder_type": "minor_self"},
            PPF_ROUTES, False
        )

    def test_ppf_minor_through_guardian(self):
        self.check_route(
            {
                "age": 15,
                "account_holder_type": "minor_guardian",
                "guardian_assistance_available": True
            },
            PPF_ROUTES, True, "minor_guardian"
        )


if __name__ == "__main__":
    unittest.main()
