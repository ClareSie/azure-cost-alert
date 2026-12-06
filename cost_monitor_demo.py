"""Offline cost-threshold demo using mock data only."""

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum


class Outcome(str, Enum):
    BELOW_THRESHOLD = "below_threshold"
    ALERT_REQUIRED = "alert_required"
    MISSING_DATA = "missing_data"
    QUERY_FAILED = "query_failed"
    CURRENCY_MISMATCH = "currency_mismatch"


@dataclass(frozen=True)
class CostResult:
    amount: Decimal | None
    currency: str | None
    error: str | None = None


def evaluate_cost(
    result: CostResult,
    threshold: Decimal,
    threshold_currency: str,
) -> Outcome:
    """Evaluate mock or queried cost without treating failures as zero."""
    if result.error is not None:
        return Outcome.QUERY_FAILED
    if result.amount is None or result.currency is None:
        return Outcome.MISSING_DATA
    if result.currency.upper() != threshold_currency.upper():
        return Outcome.CURRENCY_MISMATCH
    if result.amount > threshold:
        return Outcome.ALERT_REQUIRED
    return Outcome.BELOW_THRESHOLD


def main() -> None:
    threshold = Decimal("100.00")
    cases = (
        ("低於門檻", CostResult(Decimal("82.50"), "USD")),
        ("超過門檻", CostResult(Decimal("125.00"), "USD")),
        ("資料缺漏", CostResult(None, None)),
        ("查詢失敗", CostResult(None, None, error="mock API timeout")),
    )

    for label, result in cases:
        outcome = evaluate_cost(result, threshold, "USD")
        print(f"{label}: {outcome.value}")

    print("此 Demo 僅使用假資料，不會呼叫 Azure 或傳送 Slack 訊息。")


if __name__ == "__main__":
    main()
