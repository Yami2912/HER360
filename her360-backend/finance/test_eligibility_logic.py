import unittest

from eligibility import compare, evaluate_any_route_detail


class TestEligibilityComparator(unittest.TestCase):

    def setUp(self):
        self.income_rule = {
            "attribute": "residence_area",
            "values": {
                "rural": 98000,
                "urban": 120000
            }
        }

    def test_rural_income_below_threshold(self):
        self.assertIs(
            compare(90000, "lt_by", self.income_rule,
                    {"residence_area": "rural"}),
            True
        )

    def test_rural_income_equal_to_threshold(self):
        self.assertIs(
            compare(98000, "lt_by", self.income_rule,
                    {"residence_area": "rural"}),
            False
        )

    def test_urban_income_below_threshold(self):
        self.assertIs(
            compare(110000, "lt_by", self.income_rule,
                    {"residence_area": "urban"}),
            True
        )

    def test_missing_residence_area(self):
        self.assertIs(
            compare(90000, "lt_by", self.income_rule,
                    {"residence_area": None}),
            None
        )

    def test_missing_profile_value(self):
        self.assertIs(compare(None, "eq", "OBC", {}), None)


class TestMaharashtraSwarnimaIncomeRoutes(unittest.TestCase):

    def setUp(self):
        self.swarnima_rule = {
            "routes": [
                {
                    "name": "rural",
                    "conditions": [
                        {
                            "attribute": "residence_area",
                            "operator": "eq",
                            "value": "rural"
                        },
                        {
                            "attribute": "annual_family_income",
                            "operator": "lte",
                            "value": 98000
                        }
                    ]
                },
                {
                    "name": "urban",
                    "conditions": [
                        {
                            "attribute": "residence_area",
                            "operator": "eq",
                            "value": "urban"
                        },
                        {
                            "attribute": "annual_family_income",
                            "operator": "lte",
                            "value": 120000
                        }
                    ]
                }
            ]
        }

    def evaluate(self, residence, income):
        profile = {
            "residence_area": residence,
            "annual_family_income": income
        }
        return evaluate_any_route_detail(
            profile,
            self.swarnima_rule
        )

    def test_rural_income_at_exact_limit_passes(self):
        result = self.evaluate("rural", 98000)
        self.assertIs(result["result"], True)
        self.assertEqual(result["matched_route"], "rural")

    def test_rural_income_above_limit_fails(self):
        result = self.evaluate("rural", 98001)
        self.assertIs(result["result"], False)

    def test_urban_income_at_exact_limit_passes(self):
        result = self.evaluate("urban", 120000)
        self.assertIs(result["result"], True)
        self.assertEqual(result["matched_route"], "urban")

    def test_urban_income_above_limit_fails(self):
        result = self.evaluate("urban", 120001)
        self.assertIs(result["result"], False)

    def test_rural_income_cannot_use_urban_limit(self):
        result = self.evaluate("rural", 120000)
        self.assertIs(result["result"], False)

    def test_urban_income_can_be_below_rural_limit(self):
        result = self.evaluate("urban", 98000)
        self.assertIs(result["result"], True)
        self.assertEqual(result["matched_route"], "urban")

    def test_missing_residence_returns_unknown(self):
        result = self.evaluate(None, 90000)
        self.assertIsNone(result["result"])
        self.assertTrue(result["unknown_routes"])

    def test_missing_income_returns_unknown(self):
        result = self.evaluate("rural", None)
        self.assertIsNone(result["result"])
        self.assertTrue(result["unknown_routes"])


if __name__ == "__main__":
    unittest.main()
