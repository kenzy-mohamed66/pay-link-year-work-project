"""FR-27 (US-39, US-40): a completed payment is refunded through a request."""
from decimal import Decimal

import pytest

from app.dev_stubs import Audit
from app.payments.model import Payment, Status
from app.payments.service import PaymentNotFound
from app.refunds.service import (
    DuplicateRefund,
    MemoryRefunds,
    NotYourPayment,
    RefundConflict,
    RefundError,
    RefundNotFound,
    RefundService,
)
from app.wallet.service import WalletService


class Payments:
    def __init__(self):
        self.items = {}

    def get(self, payment_id):
        if payment_id not in self.items:
            raise PaymentNotFound(payment_id)
        return self.items[payment_id]


@pytest.fixture
def world():
    audit, wallet, payments = Audit(), WalletService(), Payments()
    wallet.top_up("sara", Decimal("1000.00"))
    refunds = RefundService(payments, wallet, audit, MemoryRefunds())
    return refunds, wallet, payments, audit


def completed(world, status=Status.COMPLETED):
    refunds, wallet, payments, _ = world
    payment = Payment(customer_id="sara", amount=Decimal("350.00"), fee=Decimal("2.50"))
    wallet.hold(payment)
    wallet.capture(payment)
    payment.status = status
    payments.items[payment.id] = payment
    return payment


def test_request_is_pending_and_moves_no_money(world):
    refunds, wallet, *_ = world
    payment = completed(world)
    item = refunds.request("sara", payment.id, "paid the wrong meter")
    assert (item.status, item.amount) == ("PENDING", Decimal("352.50"))
    assert payment.status is Status.COMPLETED
    assert wallet.available("sara") == Decimal("647.50")


@pytest.mark.parametrize("status", [Status.FAILED, Status.UNKNOWN, Status.REFUNDED])
def test_only_completed_payments_can_be_refunded(world, status):
    refunds, *_ = world
    payment = completed(world, status)
    with pytest.raises(RefundError, match=status.value):
        refunds.request("sara", payment.id, "reason")


def test_other_customers_payment_is_refused(world):
    refunds, *_ = world
    payment = completed(world)
    with pytest.raises(NotYourPayment):
        refunds.request("omar", payment.id, "reason")


def test_unknown_payment(world):
    refunds, *_ = world
    with pytest.raises(PaymentNotFound):
        refunds.request("sara", "nope", "reason")


def test_second_request_is_a_duplicate_until_the_first_is_rejected(world):
    refunds, *_ = world
    payment = completed(world)
    first = refunds.request("sara", payment.id, "reason")
    with pytest.raises(DuplicateRefund):
        refunds.request("sara", payment.id, "again")
    refunds.reject("support-1", first.id, "not allowed")
    assert refunds.request("sara", payment.id, "new reason").status == "PENDING"


def test_approval_credits_the_wallet_once_and_is_audited(world):
    refunds, wallet, _, audit = world
    payment = completed(world)
    item = refunds.request("sara", payment.id, "reason")
    refunds.approve("support-1", item.id)
    with pytest.raises(RefundConflict):
        refunds.approve("support-1", item.id)
    assert wallet.available("sara") == Decimal("1000.00")
    assert [e.entry_type for e in wallet.history("sara")].count("REFUND") == 1
    assert any(r[:2] == ("support-1", "REFUND_APPROVED") for r in audit.records)
    with pytest.raises(DuplicateRefund):
        refunds.request("sara", payment.id, "after approval")


def test_rejection_moves_no_money_and_keeps_the_reason(world):
    refunds, wallet, *_ = world
    payment = completed(world)
    item = refunds.request("sara", payment.id, "reason")
    refunds.reject("support-1", item.id, "the bill was valid")
    assert wallet.available("sara") == Decimal("647.50")
    [stored] = refunds.mine("sara")
    assert (stored.status, stored.decision_reason) == ("REJECTED", "the bill was valid")
    with pytest.raises(RefundConflict):
        refunds.approve("support-1", item.id)


def test_unknown_request(world):
    refunds, *_ = world
    with pytest.raises(RefundNotFound):
        refunds.approve("support-1", "nope")


def test_the_wallet_refunds_a_charged_payment_only_once():
    wallet = WalletService()
    wallet.top_up("sara", Decimal("500.00"))
    bill = Payment(customer_id="sara", amount=Decimal("100.00"), fee=Decimal("2.50"))
    assert wallet.refund(bill) is False  # nothing was charged yet
    wallet.hold(bill)
    wallet.capture(bill)
    assert wallet.refund(bill) is True
    assert wallet.refund(bill) is False
    assert wallet.available("sara") == Decimal("500.00")
    assert wallet.available("PAYLINK") == Decimal("-100.00")  # fee income 2.50 - 102.50
