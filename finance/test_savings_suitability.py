
import unittest

from savings_suitability import assess_savings_suitability
from savings_suitability import assess_deposit_affordability

class TestSavingsSuitability(unittest.TestCase):
    
    def test_ppf_planned_annual_deposit(self):
        result = assess_deposit_affordability(
            "Public Provident Fund",
            {"planned_lump_sum_amount": 50000}
        )
        self.assertEqual(result["status"], "meets_minimum")
        self.assertEqual(result["amount_assessed"], 50000)

    def test_ppf_below_minimum(self):
        result = assess_deposit_affordability(
            "Public Provident Fund",
            {"planned_lump_sum_amount": 400}
        )
        self.assertEqual(result["status"], "below_minimum")

    def test_ppf_annual_limit(self):
        result = assess_deposit_affordability(
            "Public Provident Fund",
            {"planned_lump_sum_amount": 160000}
        )
        self.assertEqual(result["status"], "exceeds_scheme_limit")

    def test_rd_monthly_capacity(self):
        result = assess_deposit_affordability(
            "National Savings Recurring Deposit Account",
            {"monthly_savings_capacity": 5000}
        )
        self.assertEqual(result["status"], "meets_minimum")
        self.assertEqual(result["period"], "month")

    def test_rd_below_minimum(self):
        result = assess_deposit_affordability(
            "National Savings Recurring Deposit Account",
            {"monthly_savings_capacity": 50}
        )
        self.assertEqual(result["status"], "below_minimum")

    def test_td_planned_lump_sum(self):
        result = assess_deposit_affordability(
            "National Savings Time Deposit Account",
            {"planned_lump_sum_amount": 15000}
        )
        self.assertEqual(result["status"], "meets_minimum")

    def test_mis_single_account_limit(self):
        result = assess_deposit_affordability(
            "Post Office Monthly Income Scheme",
            {
                "planned_lump_sum_amount": 950000,
                "account_holder_type": "single_adult"
            }
        )
        self.assertEqual(result["status"], "exceeds_scheme_limit")

    def test_mis_joint_account_limit(self):
        result = assess_deposit_affordability(
            "Post Office Monthly Income Scheme",
            {
                "planned_lump_sum_amount": 1200000,
                "account_holder_type": "joint_adults"
            }
        )
        self.assertEqual(result["status"], "meets_minimum")

    def test_nsc_missing_amount(self):
        result = assess_deposit_affordability(
            "National Savings Certificate",
            {}
        )
        self.assertEqual(result["status"], "insufficient_information")

    def test_invalid_deposit_increment(self):
        result = assess_deposit_affordability(
            "National Savings Certificate",
            {"planned_lump_sum_amount": 1050}
        )
        self.assertEqual(result["status"], "invalid_deposit_increment")

    def test_ppf_estimated_annual_capacity(self):
        result = assess_deposit_affordability(
            "Public Provident Fund",
            {"monthly_savings_capacity": 5000}
        )
        self.assertEqual(result["status"], "meets_minimum")
        self.assertEqual(result["amount_assessed"], 60000)
        self.assertIn(
            "estimated_from_monthly_savings_capacity",
            result["amount_source"]
        )


    def test_time_deposit_with_selected_tenure(self):
        profile = {
            "investment_horizon_years": 3,
            "liquidity_need": "limited",
            "saving_pattern_preference": "lump_sum",
            "selected_td_tenure_years": 3,
        }

        result = assess_savings_suitability(
            "National Savings Time Deposit Account", profile
        )

        self.assertEqual(result["status"], "potential_fit")
        self.assertEqual(result["score"], 1.0)
        self.assertEqual(result["assessment_coverage"], 1.0)
        self.assertEqual(result["selected_tenure_years"], 3.0)

    def test_time_deposit_without_selected_tenure(self):
        profile = {
            "investment_horizon_years": 3,
            "liquidity_need": "limited",
            "saving_pattern_preference": "lump_sum",
        }

        result = assess_savings_suitability(
            "National Savings Time Deposit Account", profile
        )

        self.assertEqual(result["status"], "insufficient_information")
        self.assertEqual(result["assessment_coverage"], 0.6)
        self.assertIsNone(result["selected_tenure_years"])
        self.assertTrue(result["unknown"])

    def test_monthly_income_scheme_payout_structure(self):
        profile = {
            "investment_horizon_years": 5,
            "liquidity_need": "limited",
            "saving_pattern_preference": "lump_sum",
        }

        result = assess_savings_suitability(
            "Post Office Monthly Income Scheme", profile
        )

        self.assertEqual(result["status"], "potential_fit")
        self.assertEqual(result["score"], 1.0)
        self.assertEqual(result["deposit_structure"], "Lump-sum deposit")
        self.assertEqual(result["payout_frequency"], "Monthly interest")


if __name__ == "__main__":
    unittest.main(verbosity=2)
