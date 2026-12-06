"""Timer-triggered cost monitor using UTC calendar months."""

import logging
import os
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit
from uuid import UUID

import azure.functions as func
from azure.identity import ManagedIdentityCredential
from azure.keyvault.secrets import SecretClient
from azure.mgmt.costmanagement import CostManagementClient

from azure_adapters import AzureCostQuery, SlackNotification
from cost_monitor import NotificationStatus, run_monitor
from cost_monitor_demo import Outcome

app = func.FunctionApp()
logger = logging.getLogger(__name__)


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise ValueError(f"Missing required setting: {name}")
    return value


@app.timer_trigger(schedule="0 0 1 * * *", arg_name="timer", use_monitor=True)
def cost_monitor_timer(timer: func.TimerRequest) -> None:
    if os.environ.get("WEBSITE_TIME_ZONE"):
        raise ValueError("Timer requires the default UTC timezone")

    try:
        subscription = str(UUID(_required("AZURE_SUBSCRIPTION_ID")))
        threshold = Decimal(_required("MONTHLY_BUDGET"))
    except (ValueError, InvalidOperation):
        raise ValueError("Invalid subscription ID or monthly budget") from None
    currency = _required("BUDGET_CURRENCY")
    vault_url = _required("KEY_VAULT_URL")
    try:
        vault = urlsplit(vault_url)
        valid_vault = (
            vault.scheme == "https"
            and vault.hostname is not None
            and vault.hostname.endswith(".vault.azure.net")
            and vault.port in (None, 443)
            and vault.username is None
            and vault.password is None
            and vault.path in ("", "/")
            and not vault.query
            and not vault.fragment
        )
    except ValueError:
        raise ValueError("Invalid Key Vault URL") from None
    if not valid_vault:
        raise ValueError("Invalid Key Vault URL")
    secret_name = _required("SLACK_SECRET_NAME")
    label = _required("SUBSCRIPTION_LABEL")
    if len(label) > 80 or any(char in label for char in "\r\n"):
        raise ValueError("Invalid subscription label")

    if timer.past_due:
        logger.warning("Scheduled execution is past due")
    credential = ManagedIdentityCredential(retry_total=0)
    with credential, CostManagementClient(credential, retry_total=0) as cost_client, SecretClient(
        vault_url, credential, retry_total=0
    ) as secrets:
        query = AzureCostQuery(cost_client, f"/subscriptions/{subscription}")
        slack = SlackNotification(secrets, secret_name)
        result = run_monitor(
            datetime.now(timezone.utc),
            threshold,
            currency,
            query,
            lambda message: slack(f"訂用帳戶：{label}\n{message}"),
        )
    if result.outcome in (Outcome.QUERY_FAILED, Outcome.MISSING_DATA, Outcome.CURRENCY_MISMATCH):
        raise RuntimeError(f"Cost check failed: {result.outcome.value}")
    if result.notification in (NotificationStatus.SECRET_FAILED, NotificationStatus.SEND_FAILED):
        raise RuntimeError(f"Notification failed: {result.notification.value}")
