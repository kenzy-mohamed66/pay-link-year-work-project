"""Chain of Responsibility: each rule rejects a payment or passes it on."""
from datetime import timedelta
from decimal import Decimal

from app.payments.model import Status

NOT_SPENT = {Status.REJECTED, Status.FAILED, Status.REFUNDED}


class Rule:
    def __init__(self, next_rule=None):
        self.next_rule = next_rule

    def check(self, payment) -> str | None:
        reason = self.reason(payment)
        if reason or self.next_rule is None:
            return reason
        return self.next_rule.check(payment)

    def reason(self, payment) -> str | None:
        raise NotImplementedError


class BlockedAccount(Rule):
    def __init__(self, accounts, next_rule=None):
        super().__init__(next_rule)
        self.accounts = accounts

    def reason(self, payment):
        if self.accounts.is_blocked(payment.customer_id, payment.created_at):
            return "account blocked"
        return None


class Velocity(Rule):
    def __init__(self, accounts, history, next_rule=None):
        super().__init__(next_rule)
        self.accounts, self.history = accounts, history

    def reason(self, payment):
        start = payment.created_at - timedelta(seconds=60)
        earlier = [
            p
            for p in self.history(payment.customer_id)
            if p.id != payment.id and start < p.created_at <= payment.created_at
        ]
        if len(earlier) < 5:
            return None
        until = payment.created_at + timedelta(minutes=10)
        self.accounts.block(payment.customer_id, until)
        return "too many payments, account blocked for 10 minutes"


class DailyLimit(Rule):
    def __init__(self, accounts, history, next_rule=None):
        super().__init__(next_rule)
        self.accounts, self.history = accounts, history

    def reason(self, payment):
        verified = self.accounts.is_verified(payment.customer_id)
        limit = Decimal("30000") if verified else Decimal("5000")
        today = sum(
            (
                p.amount
                for p in self.history(payment.customer_id)
                if p.id != payment.id
                and p.status not in NOT_SPENT
                and p.created_at.date() == payment.created_at.date()
            ),
            Decimal("0"),
        )
        if today + payment.amount > limit:
            return f"daily limit of {limit} EGP exceeded"
        return None


class FraudChain:
    def __init__(self, accounts, history):
        daily = DailyLimit(accounts, history)
        velocity = Velocity(accounts, history, daily)
        self.first = BlockedAccount(accounts, velocity)

    def check(self, payment) -> str | None:
        return self.first.check(payment)
