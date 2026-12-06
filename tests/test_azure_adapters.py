import unittest
from datetime import datetime, timezone
from decimal import Decimal
from email.message import Message
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError
from urllib.parse import urlunsplit

from azure.core.exceptions import ServiceRequestError

from azure_adapters import AzureCostQuery, SlackNotification
from cost_monitor import SecretFailure, ServiceFailure, TransientFailure, current_month
from cost_monitor_demo import CostResult
from function_app import app


class AzureCostQueryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = Mock()
        self.query = AzureCostQuery(self.client, "/subscriptions/test")
        self.period = current_month(datetime(2026, 12, 1, 1, tzinfo=timezone.utc))

    def response(self, rows, columns=("PreTaxCost", "Currency"), next_link=None):
        return SimpleNamespace(
            properties=SimpleNamespace(
                rows=rows,
                columns=[SimpleNamespace(name=name) for name in columns],
                next_link=next_link,
            )
        )

    def test_builds_actual_cost_query_and_reads_columns_by_name(self) -> None:
        self.client.query.usage.return_value = self.response(
            [["USD", 101.25]], ("Currency", "PreTaxCost")
        )
        self.assertEqual(self.query(self.period), CostResult(Decimal("101.25"), "USD"))
        scope, definition = self.client.query.usage.call_args.args
        self.assertEqual(scope, "/subscriptions/test")
        self.assertEqual(definition.type, "ActualCost")
        self.assertEqual(definition.timeframe, "Custom")
        self.assertEqual(definition.time_period.from_property.isoformat(), "2026-12-01T00:00:00+00:00")
        self.assertEqual(definition.dataset.aggregation["totalCost"].name, "PreTaxCost")

    def test_empty_incomplete_and_paginated_results_are_not_zero(self) -> None:
        for result in (
            None,
            self.response([]),
            self.response([[3.0]], ("PreTaxCost",)),
            self.response([[3.0, "USD"]], next_link="more"),
            self.response([[3.0, "USD"], [4.0, "EUR"]]),
        ):
            with self.subTest(result=result):
                self.client.query.usage.return_value = result
                self.assertEqual(self.query(self.period), CostResult(None, None))

    def test_network_failure_is_retryable(self) -> None:
        self.client.query.usage.side_effect = ServiceRequestError("simulated failure")
        with self.assertRaises(TransientFailure):
            self.query(self.period)


class SlackNotificationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.secrets = Mock()
        self.secrets.get_secret.return_value.value = urlunsplit(
            ("https", "hooks.slack.com", "/services/test", "", "")
        )
        self.notify = SlackNotification(self.secrets, "test-secret")

    @patch("azure_adapters.build_opener")
    def test_notification_posts_json_without_redirects(self, build: Mock) -> None:
        response = build.return_value.open.return_value.__enter__.return_value
        response.status = 200
        response.read.return_value = b"ok"
        self.notify("example")
        request = build.return_value.open.call_args.args[0]
        self.assertEqual(request.method, "POST")
        self.assertEqual(request.data, b'{"text": "example"}')
        self.secrets.get_secret.assert_called_once_with("test-secret")

    @patch("azure_adapters.build_opener")
    def test_rate_limit_is_retryable_with_server_delay(self, build: Mock) -> None:
        headers = Message()
        headers["Retry-After"] = "30"
        build.return_value.open.side_effect = HTTPError("", 429, "", headers, None)
        with self.assertRaises(TransientFailure) as caught:
            self.notify("example")
        self.assertEqual(caught.exception.retry_after, 30)

    @patch("azure_adapters.build_opener")
    def test_permanent_http_error_does_not_retry(self, build: Mock) -> None:
        build.return_value.open.side_effect = HTTPError("", 403, "", Message(), None)
        with self.assertRaises(ServiceFailure) as caught:
            self.notify("example")
        self.assertNotIsInstance(caught.exception, TransientFailure)

    @patch("azure_adapters.build_opener")
    def test_timeout_is_retryable(self, build: Mock) -> None:
        build.return_value.open.side_effect = URLError(TimeoutError())
        with self.assertRaises(TransientFailure):
            self.notify("example")

    @patch("azure_adapters.build_opener")
    def test_invalid_secret_never_sends(self, build: Mock) -> None:
        self.secrets.get_secret.return_value.value = urlunsplit(
            ("https", "example.invalid", "/services/test", "", "")
        )
        with self.assertRaises(SecretFailure):
            self.notify("example")
        build.assert_not_called()

    @patch("azure_adapters.build_opener")
    def test_secret_access_failure_is_reported_without_sending(self, build: Mock) -> None:
        self.secrets.get_secret.side_effect = ServiceFailure("simulated failure")
        with self.assertRaises(SecretFailure):
            self.notify("example")
        build.assert_not_called()


class TimerSafetyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.handler = staticmethod(app.get_functions()[0].get_user_function())

    @patch.dict("os.environ", {"WEBSITE_TIME_ZONE": "Asia/Taipei"}, clear=True)
    @patch("function_app.ManagedIdentityCredential")
    def test_non_utc_timer_timezone_blocks_before_azure_calls(self, credential: Mock) -> None:
        with self.assertRaisesRegex(ValueError, "default UTC"):
            self.handler(Mock(past_due=False))
        credential.assert_not_called()

    @patch.dict("os.environ", {
        "AZURE_SUBSCRIPTION_ID": "00000000-0000-0000-0000-000000000000",
        "MONTHLY_BUDGET": "100",
        "BUDGET_CURRENCY": "USD",
        "KEY_VAULT_URL": urlunsplit(("https", "example.vault.azure.net", "", "", "")),
        "SLACK_SECRET_NAME": "test-secret",
        "SUBSCRIPTION_LABEL": "test",
    }, clear=True)
    @patch("azure_adapters.build_opener")
    @patch("function_app.SecretClient")
    @patch("function_app.CostManagementClient")
    @patch("function_app.ManagedIdentityCredential")
    def test_timer_wires_mocked_cost_secret_and_notification(
        self, credential: Mock, cost_client: Mock, secret_client: Mock, build: Mock
    ) -> None:
        del credential
        props = SimpleNamespace(
            rows=[[150, "USD"]],
            columns=[SimpleNamespace(name="PreTaxCost"), SimpleNamespace(name="Currency")],
            next_link=None,
        )
        cost_client.return_value.__enter__.return_value.query.usage.return_value = SimpleNamespace(
            properties=props
        )
        secrets = secret_client.return_value.__enter__.return_value
        secrets.get_secret.return_value.value = urlunsplit(
            ("https", "hooks.slack.com", "/services/test", "", "")
        )
        response = build.return_value.open.return_value.__enter__.return_value
        response.status = 200
        response.read.return_value = b"ok"

        self.handler(Mock(past_due=False))

        secrets.get_secret.assert_called_once_with("test-secret")
        self.assertIn("150 USD", build.return_value.open.call_args.args[0].data.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
