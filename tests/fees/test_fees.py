"""Fee rules of brief section 2.6 (FR-16)."""
from datetime import date
from decimal import Decimal

import pytest

from app.fees.service import FeeError, FeeRule, FeeService, MemoryFees, Promotion
from app.payments.ports import Service

TODAY = date(2026, 12, 15)


def service(biller_code):
    return Service("s1", biller_code, Decimal("5"), Decimal("10000"))


@pytest.fixture
def fees():
    return FeeService(MemoryFees(), today=lambda: TODAY)


@pytest.mark.parametrize(
    "biller, amount, fee",
    [
        ("ELECTROCO", "350.00", "2.50"),
        ("AQUACO", "90.00", "2.50"),
        ("TOPUPNET", "200.00", "3.00"),  # 1.5 %
        ("TOPUPNET", "20.00", "1.00"),  # minimum 1 EGP
        ("TOPUPNET", "99.00", "1.49"),  # 1.485 is rounded up
        ("NETCO", "200.00", "2.00"),  # "up to 200" includes 200
        ("NETCO", "200.01", "4.00"),
        ("NEWBILLER", "100.00", "2.50"),  # no rule yet: the default
    ],
)
def test_fee_for_each_kind_of_biller(fees, biller, amount, fee):
    assert fees.fee_for(service(biller), Decimal(amount)) == Decimal(fee)


@pytest.mark.parametrize(
    "start, end, fee",
    [
        (date(2026, 12, 15), date(2026, 12, 20), "0.00"),  # first day
        (date(2026, 12, 1), date(2026, 12, 15), "0.00"),  # last day
        (date(2026, 12, 16), date(2026, 12, 20), "2.50"),  # not started
        (date(2026, 12, 1), date(2026, 12, 14), "2.50"),  # over
    ],
)
def test_promotion_period(fees, start, end, fee):
    fees.set_promotion(Promotion("ELECTROCO", start, end))
    assert fees.fee_for(service("ELECTROCO"), Decimal("100")) == Decimal(fee)


def test_promotion_is_only_for_the_chosen_biller(fees):
    fees.set_promotion(Promotion("ELECTROCO", TODAY, TODAY))
    assert fees.fee_for(service("AQUACO"), Decimal("100")) == Decimal("2.50")


def test_removed_promotion_stops(fees):
    fees.set_promotion(Promotion("ELECTROCO", TODAY, TODAY))
    fees.remove_promotion()
    assert fees.fee_for(service("ELECTROCO"), Decimal("100")) == Decimal("2.50")


def test_a_changed_rule_is_used_at_once(fees):
    fees.set_rule(FeeRule("ELECTROCO", "FIXED", fixed_amount=Decimal("3.00")))
    assert fees.fee_for(service("ELECTROCO"), Decimal("100")) == Decimal("3.00")


@pytest.mark.parametrize(
    "rule",
    [
        FeeRule("X", "FREE"),
        FeeRule("X", "FIXED"),  # amount is missing
        FeeRule("X", "FIXED", fixed_amount=Decimal("-1")),
        FeeRule("X", "PERCENT", percent_rate=Decimal("1.5")),  # no minimum
    ],
)
def test_bad_rules_are_refused(fees, rule):
    with pytest.raises(FeeError):
        fees.set_rule(rule)


def test_promotion_cannot_end_before_it_starts(fees):
    with pytest.raises(FeeError):
        fees.set_promotion(Promotion("ELECTROCO", TODAY, date(2026, 12, 14)))
