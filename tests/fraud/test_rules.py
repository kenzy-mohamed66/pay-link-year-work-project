from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.config import Rules, load_rules
from app.fraud.rules import FraudChain
from app.payments.model import Payment, Status

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)


class FakeAccounts:
    def __init__(self):
        self.verified = False
        self.until = {}

    def is_verified(self, user_id):
        return self.verified

    def is_blocked(self, user_id, now):
        return user_id in self.until and now < self.until[user_id]

    def block(self, user_id, until):
        self.until[user_id] = until


def payment(amount="100.00", at=NOW, status=Status.INITIATED):
    return Payment(
        customer_id="sara", amount=Decimal(amount), created_at=at, status=status
    )


@pytest.fixture
def accounts():
    return FakeAccounts()


@pytest.fixture
def history():
    return []


@pytest.fixture
def chain(accounts, history):
    return FraudChain(accounts, lambda user_id: history)


def test_normal_payment_passes(chain):
    assert chain.check(payment()) is None


def test_blocked_account_is_rejected(chain, accounts):
    accounts.block("sara", NOW + timedelta(minutes=1))
    assert chain.check(payment()) == "account blocked"


@pytest.mark.parametrize("earlier, rejected", [(4, False), (5, True)])
def test_more_than_5_payments_in_60_seconds(chain, history, earlier, rejected):
    history += [payment(at=NOW - timedelta(seconds=10)) for _ in range(earlier)]
    assert (chain.check(payment()) is not None) is rejected


def test_velocity_block_lasts_10_minutes(chain, history):
    history += [payment(at=NOW - timedelta(seconds=10)) for _ in range(5)]
    chain.check(payment())
    assert chain.check(payment(at=NOW + timedelta(minutes=9))) == "account blocked"
    assert chain.check(payment(at=NOW + timedelta(minutes=11))) is None


@pytest.mark.parametrize(
    "verified, amount, rejected",
    [(False, "100.00", False), (False, "100.01", True), (True, "100.01", False)],
)
def test_daily_limit(chain, accounts, history, verified, amount, rejected):
    accounts.verified = verified
    earlier = NOW - timedelta(hours=1)
    history.append(payment("4900.00", earlier, Status.COMPLETED))
    assert (chain.check(payment(amount)) is not None) is rejected


@pytest.mark.parametrize("status", [Status.REJECTED, Status.REFUNDED])
def test_money_not_spent_does_not_count(chain, history, status):
    history.append(payment("5000.00", NOW - timedelta(hours=1), status))
    assert chain.check(payment()) is None


def test_limits_come_from_the_rules(accounts, history):
    rules = Rules(basic_daily_limit=Decimal("50"))
    chain = FraudChain(accounts, lambda user_id: history, rules)
    assert chain.check(payment("50.01")) is not None


def test_rules_are_read_from_the_environment():
    rules = load_rules({"BASIC_DAILY_LIMIT": "4000", "VELOCITY_MAX": "3"})
    assert (rules.basic_daily_limit, rules.velocity_max) == (Decimal("4000"), 3)
    assert rules.verified_daily_limit == Decimal("30000")


def test_negative_rule_is_refused():
    with pytest.raises(ValueError):
        load_rules({"BASIC_DAILY_LIMIT": "-1"})
