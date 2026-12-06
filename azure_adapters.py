"""Azure and Slack adapters. Live behavior requires separate validation."""

import json
import math
import ssl
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from typing import NoReturn
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from azure.core.exceptions import (
    AzureError,
    HttpResponseError,
    ServiceRequestError,
    ServiceResponseError,
)
from azure.keyvault.secrets import SecretClient
from azure.mgmt.costmanagement import CostManagementClient
from azure.mgmt.costmanagement.models import (
    QueryAggregation,
    QueryDataset,
    QueryDefinition,
    QueryTimePeriod,
)

from cost_monitor import ReportingPeriod, SecretFailure, ServiceFailure, TransientFailure, retry_transient
from cost_monitor_demo import CostResult


def _retry_after(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        seconds = float(value)
    except ValueError:
        try:
            target = parsedate_to_datetime(value)
            if target.utcoffset() is None:
                raise ValueError("Retry-After date has no timezone")
            seconds = (target - datetime.now(timezone.utc)).total_seconds()
        except (TypeError, ValueError, OverflowError):
            raise ServiceFailure("Invalid retry delay") from None
    if not math.isfinite(seconds):
        raise ServiceFailure("Invalid retry delay")
    return max(0.0, seconds)


def _raise_azure_failure(error: AzureError) -> NoReturn:
    if isinstance(error, HttpResponseError):
        status = error.status_code
        if status in (408, 429, 500, 502, 503, 504):
            headers = error.response.headers if error.response is not None else {}
            delay = headers.get("x-ms-ratelimit-microsoft.consumption-retry-after")
            if delay is None:
                delay = headers.get("Retry-After")
            raise TransientFailure(_retry_after(delay)) from None
    if isinstance(error, (ServiceRequestError, ServiceResponseError)):
        raise TransientFailure() from None
    raise ServiceFailure("Azure request failed") from None


class AzureCostQuery:
    def __init__(self, client: CostManagementClient, scope: str) -> None:
        self.client = client
        self.scope = scope

    def __call__(self, period: ReportingPeriod) -> CostResult:
        definition = QueryDefinition(
            type="ActualCost",
            timeframe="Custom",
            time_period=QueryTimePeriod(
                from_property=period.start.astimezone(timezone.utc),
                to=period.end.astimezone(timezone.utc),
            ),
            dataset=QueryDataset(
                aggregation={"totalCost": QueryAggregation(name="PreTaxCost", function="Sum")}
            ),
        )
        try:
            result = self.client.query.usage(self.scope, definition)
        except AzureError as error:
            _raise_azure_failure(error)

        if result is None or result.properties is None:
            return CostResult(None, None)
        properties = result.properties
        if properties.next_link or not properties.columns or not properties.rows:
            return CostResult(None, None)
        names = [column.name for column in properties.columns]
        if names.count("PreTaxCost") != 1 or names.count("Currency") != 1:
            return CostResult(None, None)
        if len(properties.rows) != 1:
            return CostResult(None, None)
        row = properties.rows[0]
        cost_index, currency_index = names.index("PreTaxCost"), names.index("Currency")
        if len(row) != len(names) or not isinstance(row[currency_index], str):
            return CostResult(None, None)
        value = row[cost_index]
        if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
            return CostResult(None, None)
        try:
            amount = Decimal(str(value))
        except InvalidOperation:
            return CostResult(None, None)
        if not amount.is_finite():
            return CostResult(None, None)
        return CostResult(amount, row[currency_index])


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, _req, _fp, _code, _msg, _headers, _newurl):
        return None


class SlackNotification:
    def __init__(self, secrets: SecretClient, secret_name: str) -> None:
        self.secrets = secrets
        self.secret_name = secret_name
        self._webhook: str | None = None

    def _read_webhook(self) -> str:
        def get_secret() -> str:
            try:
                value = self.secrets.get_secret(self.secret_name).value
            except AzureError as error:
                _raise_azure_failure(error)
            if not value:
                raise ServiceFailure("Empty notification secret")
            return value

        try:
            value = retry_transient(get_secret)
        except ServiceFailure:
            raise SecretFailure("Notification secret retrieval failed") from None

        try:
            parsed = urlsplit(value)
            port = parsed.port
        except ValueError:
            raise SecretFailure("Invalid notification secret") from None
        if (
            parsed.scheme != "https"
            or parsed.hostname not in ("hooks.slack.com", "hooks.slack-gov.com")
            or port not in (None, 443)
            or parsed.username is not None
            or parsed.password is not None
            or not parsed.path.startswith("/services/")
            or parsed.query
            or parsed.fragment
        ):
            raise SecretFailure("Invalid notification secret")
        return value

    def __call__(self, message: str) -> None:
        if self._webhook is None:
            self._webhook = self._read_webhook()
        request = Request(
            self._webhook,
            data=json.dumps({"text": message}, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )
        try:
            with build_opener(_NoRedirect()).open(request, timeout=15) as response:
                if response.status != 200 or response.read(256).strip() != b"ok":
                    raise ServiceFailure("Notification rejected")
        except HTTPError as error:
            if error.code in (408, 429, 500, 502, 503, 504):
                raise TransientFailure(_retry_after(error.headers.get("Retry-After"))) from None
            raise ServiceFailure("Notification rejected") from None
        except URLError as error:
            if isinstance(error.reason, ssl.SSLError):
                raise ServiceFailure("Notification TLS failed") from None
            raise TransientFailure() from None
        except (TimeoutError, HTTPException, ConnectionError):
            raise TransientFailure() from None
