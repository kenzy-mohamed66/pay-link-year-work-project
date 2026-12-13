from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier

import pytest

from app.payments.model import Payment
from app.payments.ports import InsufficientFunds
from app.wallet.service import WalletService


def payment(amount="350.00"):
    return Payment(customer_id="sara", amount=Decimal(amount), fee=Decimal("2.50"))


@pytest.fixture
def wallet():
    service = WalletService()
    service.top_up("sara", Decimal("1000.00"))
    return service


def balances(wallet):
    return wallet.available("sara"), wallet.held("sara")


def test_hold_moves_money_from_available_to_held_once(wallet):
    bill = payment()
    wallet.hold(bill)
    wallet.hold(bill)  # repeating must change nothing
    assert balances(wallet) == (Decimal("647.50"), Decimal("352.50"))


def test_release_returns_the_money_once(wallet):
    bill = payment()
    wallet.hold(bill)
    wallet.release(bill)
    wallet.release(bill)
    assert balances(wallet) == (Decimal("1000.00"), Decimal("0"))


def test_capture_spends_the_held_money_once(wallet):
    bill = payment()
    wallet.hold(bill)
    wallet.capture(bill)
    wallet.capture(bill)
    wallet.release(bill)  # a captured payment cannot be released
    assert balances(wallet) == (Decimal("647.50"), Decimal("0"))


def test_two_payments_at_once_never_make_the_balance_negative(wallet):
    start = Barrier(2)

    def pay(bill):
        start.wait()
        try:
            wallet.hold(bill)
            return True
        except InsufficientFunds:
            return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(pay, [payment("600.00"), payment("600.00")]))

    assert sorted(results) == [False, True]
    assert balances(wallet) == (Decimal("397.50"), Decimal("602.50"))


@pytest.mark.parametrize(
    "agent_id, fee, commission, income",
    [
        (None, "2.50", "0", "2.50"),
        ("agent-1", "2.50", "1.00", "1.50"),
        ("agent-1", "1.01", "0.40", "0.61"),  # 0.404 is rounded to 0.40
    ],
)
def test_capture_books_fee_income_and_commission_once(
    wallet, agent_id, fee, commission, income
):
    bill = Payment(
        customer_id="sara",
        amount=Decimal("100.00"),
        fee=Decimal(fee),
        agent_id=agent_id,
    )
    wallet.hold(bill)
    wallet.capture(bill)
    wallet.capture(bill)
    assert wallet.available("agent-1") == Decimal(commission)
    assert wallet.available("PAYLINK") == Decimal(income)
