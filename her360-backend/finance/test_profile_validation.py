
import unittest

from app import app


class TestProfileValidation(unittest.TestCase):

    def setUp(self):
        self.client = app.test_client()

    def create_profile(self, preferences):
        return self.client.post(
            "/api/profiles",
            json={
                "profile_name": "Validation Test",
                "age": 25,
                "state": "Maharashtra",
                "employment_status": "employed",
                "financial_goals": ["save_money"],
                "preferences": preferences,
            },
        )

    def test_valid_savings_preferences(self):
        response = self.create_profile({
            "account_holder_type": "joint_adults",
            "joint_holder_count": 2,
            "existing_ppf_account": False,
            "monthly_savings_capacity": 2000,
            "liquidity_need": "medium",
            "investment_horizon_years": 3,
            "selected_td_tenure_years": 3,
            "planned_lump_sum_amount": 10000,
            "saving_pattern_preference": "lump_sum",
        })

        print("STATUS:", response.status_code)
        print("RESPONSE:", response.get_json())

        self.assertEqual(response.status_code, 201)

    def test_missing_optional_preferences_allowed(self):
        response = self.create_profile({})

        self.assertEqual(response.status_code, 201)

    def test_invalid_account_holder_type(self):
        response = self.create_profile({
            "account_holder_type": "joint_minor"
        })

        self.assertEqual(response.status_code, 400)

    def test_invalid_td_tenure(self):
        response = self.create_profile({
            "selected_td_tenure_years": 4
        })

        self.assertEqual(response.status_code, 400)

    def test_negative_savings_capacity(self):
        response = self.create_profile({
            "monthly_savings_capacity": -2000
        })

        self.assertEqual(response.status_code, 400)

    def test_invalid_liquidity(self):
        response = self.create_profile({
            "liquidity_need": "very_high"
        })

        self.assertEqual(response.status_code, 400)

    def test_invalid_boolean(self):
        response = self.create_profile({
            "existing_ppf_account": "no"
        })

        self.assertEqual(response.status_code, 400)

    def test_invalid_joint_holder_count(self):
        response = self.create_profile({
            "account_holder_type": "joint_adults",
            "joint_holder_count": 4
        })

        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main(verbosity=2)
