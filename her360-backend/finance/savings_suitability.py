
"""
HER360 Finance - Savings Product Suitability

Educational compatibility assessment only.
Does not determine legal eligibility or provide
personalised investment advice.
"""
import math

PRODUCT_PROFILES = {
    "public provident fund": {
        "minimum_horizon_years": 15,
        "liquidity": "low",
        "saving_pattern": "flexible",
        "description": "Long-term savings with restricted access.",
        "deposit_structure": "Flexible contributions",
        "payout_frequency": None
    },
    "national savings certificate": {
        "minimum_horizon_years": 5,
        "liquidity": "low",
        "saving_pattern": "lump_sum",
        "description": "Fixed five-year savings certificate.",
        "deposit_structure": "Lump-sum investment",
        "payout_frequency": "At maturity"
    },
    "national savings recurring deposit account": {
        "minimum_horizon_years": 5,
        "liquidity": "limited",
        "saving_pattern": "monthly",
        "description": "Regular monthly deposits over five years.",
        "deposit_structure": "Monthly deposits",
        "payout_frequency": "At maturity"
    },
    "national savings time deposit account": {
        "minimum_horizon_years": None,
        "tenure_options_years": [1, 2, 3, 5],
        "liquidity": "limited",
        "saving_pattern": "lump_sum",
        "description": "Fixed deposit with a selected tenure.",
        "deposit_structure": "Lump-sum deposit",
        "payout_frequency": "Annual interest"
    },
    "post office monthly income scheme": {
        "minimum_horizon_years": 5,
        "liquidity": "limited",
        "saving_pattern": "lump_sum",
        "description": "Five-year deposit with monthly interest payouts.",
        "deposit_structure": "Lump-sum deposit",
        "payout_frequency": "Monthly interest"
    }
}

LIQUIDITY_ORDER = {
    "low": 1,
    "limited": 2,
    "medium": 2,
    "high": 3
}

WEIGHTS = {
    "horizon": 0.40,
    "liquidity": 0.35,
    "saving_pattern": 0.25
}


DEPOSIT_REQUIREMENTS = {
    "public provident fund": {
        "input_field": "planned_lump_sum_amount",
        "minimum": 500,
        "maximum": 150000,
        "increment": 50,
        "period": "financial year",
        "capacity_field": "monthly_savings_capacity",
        "capacity_multiplier": 12,
    },
    "national savings recurring deposit account": {
        "input_field": "monthly_savings_capacity",
        "minimum": 100,
        "maximum": None,
        "increment": 10,
        "period": "month",
    },
    "national savings time deposit account": {
        "input_field": "planned_lump_sum_amount",
        "minimum": 1000,
        "maximum": None,
        "increment": 100,
        "period": "one-time deposit",
    },
    "post office monthly income scheme": {
        "input_field": "planned_lump_sum_amount",
        "minimum": 1000,
        "maximum": None,
        "increment": 1000,
        "period": "one-time deposit",
    },
    "national savings certificate": {
        "input_field": "planned_lump_sum_amount",
        "minimum": 1000,
        "maximum": None,
        "increment": 100,
        "period": "one-time deposit",
    },
}


def assess_deposit_affordability(product_name, profile):
    product_key = product_name.strip().lower()
    config = DEPOSIT_REQUIREMENTS.get(product_key)

    if not config:
        return {
            "status": "not_configured",
            "amount_assessed": None,
            "minimum_amount": None,
            "maximum_amount": None,
            "reasons": ["Deposit requirements are not configured."],
            "limitations": [],
        }

    input_field = config["input_field"]
    amount = profile.get(input_field)
    amount_source = input_field
    is_capacity_estimate = False

    # PPF: if no planned annual deposit is provided,
    # estimate annual capacity from monthly savings capacity.
    if product_key == "public provident fund" and amount is None:
        monthly_capacity = profile.get("monthly_savings_capacity")

        if monthly_capacity is not None:
            try:
                monthly_capacity = float(monthly_capacity)
                if monthly_capacity < 0:
                    raise ValueError

                amount = monthly_capacity * 12
                amount_source = "estimated_from_monthly_savings_capacity"
                is_capacity_estimate = True

            except (TypeError, ValueError):
                amount = None

    reasons = []
    limitations = []

    if amount is None:
        return {
            "status": "insufficient_information",
            "amount_assessed": None,
            "amount_source": None,
            "minimum_amount": config["minimum"],
            "maximum_amount": config["maximum"],
            "period": config["period"],
            "reasons": [],
            "limitations": [
                f"{input_field} was not provided."
            ],
        }

    try:
        amount = float(amount)

        if not math.isfinite(amount) or amount < 0:
            raise ValueError

    except (TypeError, ValueError):
        return {
            "status": "invalid_amount",
            "amount_assessed": None,
            "amount_source": amount_source,
            "minimum_amount": config["minimum"],
            "maximum_amount": config["maximum"],
            "period": config["period"],
            "reasons": [],
            "limitations": ["The supplied amount must be a valid non-negative number."],
        }

    minimum = config["minimum"]
    maximum = config["maximum"]
    increment = config["increment"]

    # RD uses monthly savings capacity, not a selected instalment.
    # Other products use an intended deposit amount.
    if amount < minimum:
        status = "below_minimum"
        reasons.append(
            f"The assessed amount is below the minimum of ₹{minimum:,.0f}."
        )

    elif (
         maximum is not None
         and amount > maximum
         and not is_capacity_estimate
     ):
    
     status = "exceeds_scheme_limit"
     reasons.append(
                f"Amount exceeds the scheme maximum of ₹{maximum}."
            )

    elif (
        not is_capacity_estimate
        and product_key != "national savings recurring deposit account"
        and amount % increment != 0
    ):
        status = "invalid_deposit_increment"
        reasons.append(
            f"The deposit must be in multiples of ₹{increment:,.0f}."
        )

    else:
        status = "meets_minimum"
        reasons.append(
            f"The assessed amount meets the minimum requirement of ₹{minimum:,.0f}."
        )

    if is_capacity_estimate:
        limitations.append(
            "This is an estimated annual saving capacity based on "
            "monthly savings capacity multiplied by 12. It is not "
            "a confirmed planned deposit."
        )

    if product_key == "post office monthly income scheme":
        holder_type = profile.get("account_holder_type")

        if holder_type == "single_adult":
            maximum = 900000
        elif holder_type == "joint_adults":
            maximum = 1500000
        else:
            maximum = None
            limitations.append(
                "The MIS maximum could not be assessed because "
                "the account-holder type is not a supported adult "
                "single or joint account type."
            )

        if maximum is not None and amount > maximum:
            status = "exceeds_scheme_limit"
            reasons.append(
                f"The amount exceeds the applicable account limit "
                f"of ₹{maximum:,.0f}."
            )

        elif maximum is not None:
            reasons.append(
                f"The applicable account-level maximum is ₹{maximum:,.0f}."
            )

            limitations.append(
                "This check does not verify deposits in the holder's "
                "other MIS accounts or their aggregate individual limit."
            )

    return {
        "status": status,
        "amount_assessed": round(amount, 2),
        "amount_source": amount_source,
        "minimum_amount": minimum,
        "maximum_amount": maximum,
        "deposit_increment": increment,
        "period": config["period"],
        "reasons": reasons,
        "limitations": limitations,
        "disclaimer": (
            "This checks stated amounts against published scheme "
            "deposit requirements. It does not establish personal "
            "affordability or investment suitability."
        ),
    }


def assess_savings_suitability(product_name, profile):

    product_key = product_name.strip().lower()
    product = PRODUCT_PROFILES.get(product_key)

    if not product:
        return {
            "status": "not_configured",
            "score": None,
            "assessment_coverage": 0.0,
            "ranking_score": None,
            "reasons": [],
            "concerns": [],
            "unknown": [
                "Suitability criteria are not configured for this product."
            ]
        }

    horizon = profile.get("investment_horizon_years")
    liquidity = profile.get("liquidity_need")
    saving_pattern = profile.get("saving_pattern_preference")

    reasons = []
    concerns = []
    unknown = []

    dimension_scores = {}
    assessed_weight = 0.0

    # 1. Investment horizon and selected TD tenure
    required_horizon = product["minimum_horizon_years"]

    if product_key == "national savings time deposit account":

        selected_tenure = profile.get("selected_td_tenure_years")

        if selected_tenure is None:
            unknown.append(
                "Selected Time Deposit tenure was not provided."
            )
            required_horizon = None

        else:
            try:
                selected_tenure = float(selected_tenure)

                if selected_tenure not in product["tenure_options_years"]:
                    raise ValueError

                required_horizon = selected_tenure

            except (TypeError, ValueError):
                unknown.append(
                    "Time Deposit tenure must be 1, 2, 3 or 5 years."
                )
                required_horizon = None

    if required_horizon is not None:

        if horizon is None:
            unknown.append("Investment horizon was not provided.")

        else:
            try:
                horizon = float(horizon)

                if horizon < 0:
                    raise ValueError

                if horizon < required_horizon:
                    dimension_scores["horizon"] = 0.0
                    concerns.append(
                        f"Your stated horizon is shorter than the "
                        f"selected {required_horizon:g}-year "
                        f"product tenure."
                    )
                else:
                    dimension_scores["horizon"] = 1.0
                    reasons.append(
                        f"Your stated investment horizon meets the "
                        f"{required_horizon:g}-year product tenure."
                    )

                assessed_weight += WEIGHTS["horizon"]

            except (TypeError, ValueError):
                unknown.append(
                    "Investment horizon must be a valid "
                    "non-negative number."
                )

    # 2. Liquidity compatibility
    if liquidity is None:
        unknown.append("Liquidity requirement was not provided.")

    elif liquidity not in LIQUIDITY_ORDER:
        unknown.append(
            "Liquidity requirement has an unsupported value."
        )

    else:
        required_access = LIQUIDITY_ORDER[liquidity]
        product_access = LIQUIDITY_ORDER[product["liquidity"]]

        if required_access > product_access:
            dimension_scores["liquidity"] = 0.0
            concerns.append(
                "Your need for access to money may exceed "
                "this product's liquidity characteristics."
            )
        else:
            dimension_scores["liquidity"] = 1.0
            reasons.append(
                "Your stated liquidity requirement appears compatible."
            )

        assessed_weight += WEIGHTS["liquidity"]

    # 3. Deposit contribution pattern
    if saving_pattern is None:
        unknown.append(
            "Preferred deposit contribution pattern was not provided."
        )

    elif saving_pattern not in {"monthly", "lump_sum", "flexible"}:
        unknown.append(
            "Deposit contribution pattern has an unsupported value."
        )

    else:
        expected_pattern = product["saving_pattern"]

        if (
            saving_pattern == expected_pattern
            or expected_pattern == "flexible"
        ):
            dimension_scores["saving_pattern"] = 1.0
            reasons.append(
                "Your preferred deposit pattern is compatible "
                "with the product structure."
            )
        else:
            dimension_scores["saving_pattern"] = 0.0
            concerns.append(
                "Your preferred deposit pattern differs from "
                "the product's deposit structure."
            )

        assessed_weight += WEIGHTS["saving_pattern"]

    # 4. Weighted compatibility score
    if assessed_weight > 0:
        weighted_score = sum(
            dimension_scores[name] * WEIGHTS[name]
            for name in dimension_scores
        )
        score = weighted_score / assessed_weight
    else:
        score = None

    coverage = round(assessed_weight, 4)

    ranking_score = (
        round(score * coverage, 4)
        if score is not None
        else None
    )

    if concerns:
        status = "review_carefully"
    elif unknown:
        status = "insufficient_information"
    else:
        status = "potential_fit"

    return {
        "status": status,
        "score": round(score, 4) if score is not None else None,
        "assessment_coverage": coverage,
        "ranking_score": ranking_score,
        "product_description": product["description"],
        "deposit_structure": product["deposit_structure"],
        "payout_frequency": product["payout_frequency"],
        "selected_tenure_years": (
            required_horizon
            if product_key == "national savings time deposit account"
            else None
        ),
        "reasons": reasons,
        "concerns": concerns,
        "unknown": unknown,
        "affordability": assess_deposit_affordability(
             product_name,
             profile
        ),    
        "disclaimer": (
            "Educational compatibility assessment only. "
            "Verify current scheme rules, withdrawal conditions, "
            "tax treatment and official terms."
        )
    }
