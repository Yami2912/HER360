
import unittest
from types import SimpleNamespace

from recommendation import RelevanceRanker


def make_opportunity(
    name,
    category,
    subcategory,
    geographic_scope="India"
):
    return SimpleNamespace(
        name=name,
        category=category,
        subcategory=subcategory,
        details={"geographic_scope": geographic_scope},
    )


def make_profile(
    goals,
    preferences=None,
    employment_status="employed",
    state="Maharashtra"
):
    return {
        "financial_goals": goals,
        "preferences": preferences or {},
        "employment_status": employment_status,
        "state": state,
    }


class TestRecommendationRelevance(unittest.TestCase):

    def setUp(self):
        self.ranker = RelevanceRanker()

    def test_save_money_does_not_request_business_information(self):
        profile = make_profile(["save_money"])

        opportunities = [
            make_opportunity(
                "New Swarnima Scheme for Women",
                "assistance",
                "women_backward_class_self_employment",
            ),
            make_opportunity(
                "Pradhan Mantri MUDRA Yojana",
                "loan",
                "micro_enterprise_business_credit",
            ),
            make_opportunity(
                "CGTMSE",
                "loan",
                "credit_guarantee_for_mse_lending",
            ),
        ]

        for opportunity in opportunities:
            with self.subTest(opportunity=opportunity.name):
                result = self.ranker.evaluate(profile, opportunity)

                self.assertNotIn(
                    "business_sector",
                    result["missing_information"]
                )
                self.assertNotIn(
                    "business_status",
                    result["missing_information"]
                )

    def test_business_goal_requests_required_information(self):
        profile = make_profile(["borrow_or_fund"])

        mudra = make_opportunity(
            "Pradhan Mantri MUDRA Yojana",
            "loan",
            "micro_enterprise_business_credit",
        )

        result = self.ranker.evaluate(profile, mudra)

        self.assertIn(
            "business_sector",
            result["missing_information"]
        )
        self.assertIn(
            "business_status",
            result["missing_information"]
        )

    def test_general_directories_do_not_require_business_information(self):
        profile = make_profile(["borrow_or_fund"])

        opportunities = [
            make_opportunity(
                "Women Entrepreneurship Platform",
                "assistance",
                "women_business_funding_directory",
            ),
            make_opportunity(
                "JanSamarth",
                "loan",
                "government_credit_scheme_discovery",
            ),
        ]

        for opportunity in opportunities:
            with self.subTest(opportunity=opportunity.name):
                result = self.ranker.evaluate(profile, opportunity)

                self.assertNotIn(
                    "business_sector",
                    result["missing_information"]
                )
                self.assertNotIn(
                    "business_status",
                    result["missing_information"]
                )

    def test_education_opportunities_request_education_level(self):
        profile = make_profile(["save_money"])

        opportunity = make_opportunity(
            "National Scholarship Portal",
            "assistance",
            "scholarship_discovery_application",
        )

        result = self.ranker.evaluate(profile, opportunity)

        self.assertIn(
            "education_level",
            result["missing_information"]
        )

        profile_with_education = make_profile(
            ["save_money"],
            preferences={"education_level": "graduate"},
        )

        result_with_education = self.ranker.evaluate(
            profile_with_education,
            opportunity,
        )

        self.assertNotIn(
            "education_level",
            result_with_education["missing_information"]
        )

    def test_relevance_result_does_not_make_eligibility_decisions(self):
        profile = make_profile(["save_money"])

        opportunity = make_opportunity(
            "National Savings Time Deposit Account",
            "savings",
            "fixed_term_deposit",
        )

        result = self.ranker.evaluate(profile, opportunity)

        self.assertIn("score", result)
        self.assertIn("reasons", result)
        self.assertIn("missing_information", result)

        self.assertNotIn("eligible", result)
        self.assertNotIn("eligibility_status", result)


if __name__ == "__main__":
    unittest.main()
