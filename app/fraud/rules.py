"""Fraud checks implemented using Chain of Responsibility."""

from datetime import timedelta
from decimal import Decimal

from app.config import Rules
from app.payments.model import Status

NOT_SPENT = {
    Status.REJECTED,
    Status.FAILED,
    Status.REFUNDED,
}

class FraudHandler:
    rules = Rules()

    def __init__(self):
        self.next_handler = None

    def set_next(self, handler):
        self.next_handler = handler
        return handler

    def handle(self, payment, summary_provider=None):
        if self.next_handler:
            return self.next_handler.handle(payment, summary_provider)
        return None

class BlockedAccountHandler(FraudHandler):
    def __init__(self, accounts):
        super().__init__()
        self.accounts = accounts

    def handle(self, payment, summary_provider=None):
        if self.accounts.is_blocked(
            payment.customer_id, payment.created_at
        ):
            return "account blocked"

        return super().handle(payment, summary_provider)

class VelocityHandler(FraudHandler):
    def __init__(self, accounts):
        super().__init__()
        self.accounts = accounts

    def handle(self, payment, summary_provider=None):
        summary = summary_provider()

        if summary["recent_count"] >= self.rules.velocity_max:
            self.accounts.block(
                payment.customer_id,
                payment.created_at
                + timedelta(minutes=self.rules.block_minutes),
            )
            return (
                "too many payments, account blocked for "
                f"{self.rules.block_minutes} minutes"
            )

        return super().handle(payment, summary_provider)

class DailyLimitHandler(FraudHandler):
    def __init__(self, accounts):
        super().__init__()
        self.accounts = accounts

    def handle(self, payment, summary_provider=None):
        summary = summary_provider()

        limit = (
            self.rules.verified_daily_limit
            if self.accounts.is_verified(payment.customer_id)
            else self.rules.basic_daily_limit
        )

        if summary["today_total"] + payment.amount > limit:
            return f"daily limit of {limit} EGP exceeded"

        return super().handle(payment, summary_provider)

class FraudChain:
    def __init__(self, accounts, history, rules=Rules()):
        self.history = history

        blocked = BlockedAccountHandler(accounts)
        velocity = VelocityHandler(accounts)
        daily_limit = DailyLimitHandler(accounts)

        velocity.rules = daily_limit.rules = rules

        blocked.set_next(velocity).set_next(daily_limit)

        self.first_handler = blocked

    def check(self, payment) -> str | None:
        summary_loaded = False
        summary = None

        def summary_provider():
            nonlocal summary_loaded, summary

            if not summary_loaded:
                history = self.history(payment.customer_id)

                start = payment.created_at - timedelta(
                    seconds=self.first_handler.next_handler.rules.velocity_seconds
                )

                recent_count = 0
                today_total = Decimal("0")

                for previous_payment in history:
                    if previous_payment.id == payment.id:
                        continue

                    if (
                        start < previous_payment.created_at
                        <= payment.created_at
                    ):
                        recent_count += 1

                    if (
                        previous_payment.status not in NOT_SPENT
                        and previous_payment.created_at.date()
                        == payment.created_at.date()
                    ):
                        today_total += previous_payment.amount

                summary = {
                    "recent_count": recent_count,
                    "today_total": today_total,
                }
                summary_loaded = True

            return summary

        return self.first_handler.handle(payment, summary_provider)