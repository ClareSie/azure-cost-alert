import unittest
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import Mock

from cost_monitor import (
    MonitorResult,
    NotificationStatus,
    SecretFailure,
    ServiceFailure,
    TransientFailure,
    current_month,
    run_monitor,
)
from cost_monitor_demo import CostResult, Outcome


class MonitorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 12, 1, 1, tzinfo=timezone.utc)
        self.sleep = Mock()
        self.notify = Mock()

    def run_case(self, query: Mock) -> MonitorResult:
        return run_monitor(
            self.now, Decimal("100"), "USD", query, self.notify, self.sleep
        )

    def test_utc_month_boundary(self) -> None:
        period = current_month(datetime(2026, 11, 30, 16, tzinfo=timezone.utc))
        self.assertEqual(period.start.isoformat(), "2026-11-01T00:00:00+00:00")
        self.assertEqual(period.end.isoformat(), "2026-11-30T16:00:00+00:00")
        period = current_month(datetime(2026, 12, 1, 0, tzinfo=timezone.utc))
        self.assertEqual(period.start.isoformat(), "2026-12-01T00:00:00+00:00")

    def test_below_threshold_sends_no_notification(self) -> None:
        result = self.run_case(Mock(return_value=CostResult(Decimal("100"), "USD")))
        self.assertEqual(result.outcome, Outcome.BELOW_THRESHOLD)
        self.assertEqual(result.notification, NotificationStatus.NOT_NEEDED)
        self.notify.assert_not_called()

    def test_above_threshold_sends_estimate_and_period(self) -> None:
        result = self.run_case(Mock(return_value=CostResult(Decimal("125"), "USD")))
        self.assertEqual(result.outcome, Outcome.ALERT_REQUIRED)
        self.assertEqual(result.notification, NotificationStatus.SENT)
        message = self.notify.call_args.args[0]
        self.assertIn("125 USD", message)
        self.assertIn("估計值", message)
        self.assertIn("2026-12-01T00:00:00+00:00", message)

    def test_query_failure_is_distinct_and_notifies(self) -> None:
        result = self.run_case(Mock(side_effect=ServiceFailure()))
        self.assertEqual(result.outcome, Outcome.QUERY_FAILED)
        self.assertEqual(result.notification, NotificationStatus.SENT)
        self.assertIn("query_failed", self.notify.call_args.args[0])

    def test_missing_data_and_currency_mismatch_notify_as_errors(self) -> None:
        for cost, expected in (
            (CostResult(None, None), Outcome.MISSING_DATA),
            (CostResult(Decimal("NaN"), "USD"), Outcome.MISSING_DATA),
            (CostResult(Decimal("101"), "EUR"), Outcome.CURRENCY_MISMATCH),
        ):
            with self.subTest(expected=expected):
                result = self.run_case(Mock(return_value=cost))
                self.assertEqual(result.outcome, expected)
                self.assertEqual(result.notification, NotificationStatus.SENT)
                self.assertIn(expected.value, self.notify.call_args.args[0])

    def test_retry_respects_service_wait_and_stops_after_three_attempts(self) -> None:
        query = Mock(side_effect=[TransientFailure(20), TransientFailure(), TransientFailure()])
        result = self.run_case(query)
        self.assertEqual(result.outcome, Outcome.QUERY_FAILED)
        self.assertEqual(query.call_count, 3)
        self.assertEqual([call.args[0] for call in self.sleep.call_args_list], [20, 10])

    def test_query_succeeds_after_transient_failure(self) -> None:
        query = Mock(side_effect=[TransientFailure(), CostResult(Decimal("125"), "USD")])
        result = self.run_case(query)
        self.assertEqual(result.outcome, Outcome.ALERT_REQUIRED)
        self.assertEqual(result.notification, NotificationStatus.SENT)
        self.sleep.assert_called_once_with(5)

    def test_notification_retry_and_failure_are_reported(self) -> None:
        self.notify.side_effect = [TransientFailure(), TransientFailure(), TransientFailure()]
        result = self.run_case(Mock(return_value=CostResult(Decimal("150"), "USD")))
        self.assertEqual(result.outcome, Outcome.ALERT_REQUIRED)
        self.assertEqual(result.notification, NotificationStatus.SEND_FAILED)
        self.assertEqual(self.notify.call_count, 3)

    def test_secret_failure_is_not_retried_or_logged_as_success(self) -> None:
        self.notify.side_effect = SecretFailure()
        result = self.run_case(Mock(return_value=CostResult(None, None)))
        self.assertEqual(result.outcome, Outcome.MISSING_DATA)
        self.assertEqual(result.notification, NotificationStatus.SECRET_FAILED)
        self.notify.assert_called_once()

    def test_invalid_budget_is_rejected_before_query(self) -> None:
        query = Mock()
        with self.assertRaises(ValueError):
            run_monitor(self.now, Decimal("NaN"), "USD", query, self.notify, self.sleep)
        query.assert_not_called()


if __name__ == "__main__":
    unittest.main()
