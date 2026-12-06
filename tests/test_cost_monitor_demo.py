import unittest
from decimal import Decimal

from cost_monitor_demo import CostResult, Outcome, evaluate_cost


class EvaluateCostTests(unittest.TestCase):
    def test_cost_below_threshold_does_not_require_alert(self) -> None:
        result = CostResult(Decimal("99.99"), "USD")

        self.assertEqual(
            evaluate_cost(result, Decimal("100.00"), "USD"),
            Outcome.BELOW_THRESHOLD,
        )

    def test_cost_equal_to_threshold_does_not_require_alert(self) -> None:
        result = CostResult(Decimal("100.00"), "USD")

        self.assertEqual(
            evaluate_cost(result, Decimal("100.00"), "USD"),
            Outcome.BELOW_THRESHOLD,
        )

    def test_cost_above_threshold_requires_alert(self) -> None:
        result = CostResult(Decimal("100.01"), "USD")

        self.assertEqual(
            evaluate_cost(result, Decimal("100.00"), "USD"),
            Outcome.ALERT_REQUIRED,
        )

    def test_missing_data_is_not_treated_as_zero(self) -> None:
        result = CostResult(None, None)

        self.assertEqual(
            evaluate_cost(result, Decimal("100.00"), "USD"),
            Outcome.MISSING_DATA,
        )

    def test_query_failure_is_distinct_from_missing_data(self) -> None:
        result = CostResult(None, None, error="mock API timeout")

        self.assertEqual(
            evaluate_cost(result, Decimal("100.00"), "USD"),
            Outcome.QUERY_FAILED,
        )

    def test_currency_mismatch_does_not_compare_amounts(self) -> None:
        result = CostResult(Decimal("120.00"), "EUR")

        self.assertEqual(
            evaluate_cost(result, Decimal("100.00"), "USD"),
            Outcome.CURRENCY_MISMATCH,
        )


if __name__ == "__main__":
    unittest.main()
