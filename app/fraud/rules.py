
"""Fraud checks implemented using Chain of Responsibility."""

from datetime import timedelta
from decimal import Decimal

from app.payments.model import Status


NOT_SPENT = {Status.REJECTED, Status.FAILED, Status.REFUNDED}


class FraudHandler:
    def __init__(self):
        self.next_handler = None

    def set_next(self, handler):
        self.next_handler = handler
        return handler

    def handle(self, payment):
        if self.next_handler:
            return self.next_handler.handle(payment)
        return None


class BlockedAccountHandler(FraudHandler):
    def __init__(self, accounts):
        super().__init__()
        self.accounts = accounts

    def handle(self, payment):
        if self.accounts.is_blocked(
            payment.customer_id, payment.created_at
        ):
            return "account blocked"

        return super().handle(payment)


class VelocityHandler(FraudHandler):
    def __init__(self, accounts, history):
        super().__init__()
        self.accounts = accounts
        self.history = history

    def handle(self, payment):
        user = payment.customer_id
        now = payment.created_at

        others = [
            p for p in self.history(user)
            if p.id != payment.id
        ]

        start = now - timedelta(seconds=60)

        recent = [
            p for p in others
            if start < p.created_at <= now
        ]

        if len(recent) >= 5:
            self.accounts.block(
                user, now + timedelta(minutes=10)
            )
            return "too many payments, account blocked for 10 minutes"

        return super().handle(payment)


class DailyLimitHandler(FraudHandler):
    def __init__(self, accounts, history):
        super().__init__()
        self.accounts = accounts
        self.history = history

    def handle(self, payment):
        user = payment.customer_id
        now = payment.created_at

        others = [
            p for p in self.history(user)
            if p.id != payment.id
        ]

        limit = Decimal(
            "30000" if self.accounts.is_verified(user) else "5000"
        )

        today = sum(
            (
                p.amount
                for p in others
                if p.status not in NOT_SPENT
                and p.created_at.date() == now.date()
            ),
            Decimal("0"),
        )

        if today + payment.amount > limit:
            return f"daily limit of {limit} EGP exceeded"

        return super().handle(payment)


class FraudChain:
    def __init__(self, accounts, history):
        blocked = BlockedAccountHandler(accounts)
        velocity = VelocityHandler(accounts, history)
        daily_limit = DailyLimitHandler(accounts, history)

        blocked.set_next(velocity).set_next(daily_limit)

        self.first_handler = blocked

    def check(self, payment) -> str | None:
        return self.first_handler.handle(payment)
