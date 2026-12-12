
import unittest

from eligibility import compare


class TestAlternativeRoutes(unittest.TestCase):

    def setUp(self):
        self.routes = {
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
                        {"attribute": "age", "operator": "gte", "value": 10},
                        {
                            "attribute": "guardian_assistance_available",
                            "operator": "eq",
                            "value": True
                        }
                    ]
                }
            ]
        }

    def test_adult_self_route(self):
        self.assertIs(
            compare(None, "any_route", self.routes, {"age": 25}),
            True
        )

    def test_minor_with_guardian(self):
        self.assertIs(
            compare(
                None, "any_route", self.routes,
                {"age": 15, "guardian_assistance_available": True}
            ),
            True
        )

    def test_minor_missing_guardian_information(self):
        self.assertIs(
            compare(None, "any_route", self.routes, {"age": 15}),
            None
        )

    def test_unknown_followed_by_definite_failure(self):
        routes = {
            "routes": [
                {
                    "conditions": [
                        {
                            "attribute": "guardian_assistance_available",
                            "operator": "eq",
                            "value": True
                        },
                        {"attribute": "age", "operator": "gte", "value": 18}
                    ]
                }
            ]
        }

        self.assertIs(
            compare(None, "any_route", routes, {"age": 15}),
            False
        )

    def test_no_pass_one_unknown(self):
        routes = {
            "routes": [
                {
                    "conditions": [
                        {"attribute": "age", "operator": "gte", "value": 18}
                    ]
                },
                {
                    "conditions": [
                        {
                            "attribute": "guardian_assistance_available",
                            "operator": "eq",
                            "value": True
                        }
                    ]
                }
            ]
        }

        self.assertIs(
            compare(None, "any_route", routes, {"age": 15}),
            None
        )

    def test_all_routes_fail(self):
        self.assertIs(
            compare(None, "any_route", self.routes, {"age": 5}),
            False
        )


if __name__ == "__main__":
    unittest.main()
