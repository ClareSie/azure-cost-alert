"""Cost monitor orchestration, also testable without Azure or Slack.

The reporting period does not establish how Azure assigns costs to that period.
"""

import logging
import math
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import TypeVar

from cost_monitor_demo import CostResult, Outcome, evaluate_cost

logger = logging.getLogger(__name__)
T = TypeVar("T")


class ServiceFailure(Exception):
    """A service operation failed without a safe-to-log error message."""


class TransientFailure(ServiceFailure):
    def __init__(self, retry_after: float | None = None) -> None:
        if retry_after is not None and (
            not math.isfinite(retry_after) or retry_after < 0
        ):
            raise ValueError("retry_after must be finite and non-negative")
        self.retry_after = retry_after
        super().__init__("Temporary service failure")


class SecretFailure(ServiceFailure):
    """The notification secret could not be retrieved."""


class NotificationStatus(str, Enum):
    NOT_NEEDED = "not_needed"
    SENT = "sent"
    SECRET_FAILED = "secret_failed"
    SEND_FAILED = "send_failed"


@dataclass(frozen=True)
class ReportingPeriod:
    start: datetime
    end: datetime


@dataclass(frozen=True)
class MonitorResult:
    outcome: Outcome
    notification: NotificationStatus


def current_month(now: datetime) -> ReportingPeriod:
    if now.utcoffset() is None:
        raise ValueError("now must include a timezone")
    utc_now = now.astimezone(timezone.utc)
    return ReportingPeriod(
        start=utc_now.replace(day=1, hour=0, minute=0, second=0, microsecond=0),
        end=utc_now,
    )


def retry_transient(
    operation: Callable[[], T], sleep: Callable[[float], None] = time.sleep
) -> T:
    for attempt in range(3):
        try:
            return operation()
        except TransientFailure as error:
            if attempt == 2:
                raise
            delay = (5.0, 10.0)[attempt]
            if error.retry_after is not None:
                delay = max(delay, error.retry_after)
            sleep(delay)
    raise AssertionError("unreachable")


def run_monitor(
    now: datetime,
    threshold: Decimal,
    currency: str,
    query: Callable[[ReportingPeriod], CostResult],
    notify: Callable[[str], None],
    sleep: Callable[[float], None] = time.sleep,
) -> MonitorResult:
    if not threshold.is_finite() or threshold < 0:
        raise ValueError("threshold must be finite and non-negative")
    if len(currency) != 3 or not currency.isascii() or not currency.isalpha():
        raise ValueError("currency must be a three-letter ASCII code")

    period = current_month(now)
    try:
        cost = retry_transient(lambda: query(period), sleep)
    except ServiceFailure:
        logger.error("Cost query failed")
        cost = CostResult(None, None, error="query_failed")

    if cost.amount is not None and not cost.amount.is_finite():
        cost = CostResult(None, cost.currency, error=cost.error)
    if cost.currency is not None and not cost.currency.strip():
        cost = CostResult(cost.amount, None, error=cost.error)
    outcome = evaluate_cost(cost, threshold, currency)

    if outcome is Outcome.BELOW_THRESHOLD:
        logger.info("Cost is not above threshold")
        return MonitorResult(outcome, NotificationStatus.NOT_NEEDED)

    if outcome is Outcome.ALERT_REQUIRED:
        message = (
            f"本月成本超過預算：{cost.amount} {cost.currency}；"
            f"預算 {threshold} {currency}。"
            f"期間 {period.start.isoformat()} 至 {period.end.isoformat()}。"
            "當期成本為估計值，可能延遲或修正。"
        )
    else:
        logger.error("Cost check failed: %s", outcome.value)
        message = f"成本檢查失敗：{outcome.value}。請檢查服務日誌。"

    try:
        retry_transient(lambda: notify(message), sleep)
    except SecretFailure:
        logger.error("Notification secret retrieval failed")
        return MonitorResult(outcome, NotificationStatus.SECRET_FAILED)
    except ServiceFailure:
        logger.error("Notification delivery failed")
        return MonitorResult(outcome, NotificationStatus.SEND_FAILED)

    return MonitorResult(outcome, NotificationStatus.SENT)
