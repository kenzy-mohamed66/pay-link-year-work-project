"""Hard cases 3 and 4, and double approval, against a real PostgreSQL database."""
import os
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from random import randrange

import pytest

DSN = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DSN, reason="needs a PostgreSQL database")

from app.accounts.postgres import PostgresAccounts, PostgresAudit  # noqa: E402
from app.catalog.postgres_service import PostgresCatalogService  # noqa: E402
from app.dev_stubs import AllowAll, Events, FakeBiller, FixedFee  # noqa: E402
from app.payments.postgres_repository import PostgresPayments  # noqa: E402
from app.payments.service import PaymentService, PayRequest  # noqa: E402
from app.refunds.postgres import PostgresRefunds  # noqa: E402
from app.refunds.service import RefundConflict, RefundService  # noqa: E402
from app.wallet.postgres import PostgresWallet  # noqa: E402


class Stack:
    def __init__(self, balance="1000.00"):
        self.audit = PostgresAudit(DSN)
        self.user = PostgresAccounts(self.audit, DSN).register(
            "Concurrency", f"010{randrange(10**8):08d}"
        )
        catalog = PostgresCatalogService(self.audit, DSN)
        biller = catalog.add_biller("t", f"C{randrange(10**8)}", "Test", "REST")
        self.service = catalog.add_service(
            "t", biller.id, "Bill", Decimal("5"), Decimal("10000"), ["meter"]
        )
        self.wallet = PostgresWallet(DSN)
        self.wallet.top_up(self.user.id, Decimal(balance))
        self.biller = FakeBiller(delay=0.05)
        self.payments = PaymentService(
            PostgresPayments(DSN), catalog.payable, self.biller, self.wallet,
            FixedFee(), AllowAll(), Events(), self.audit,
        )

    def request(self, key, amount="600.00"):
        return PayRequest(self.user.id, self.service.id, Decimal(amount), key)

    def balances(self):
        wallet = PostgresWallet(DSN)  # a new object, like after a restart
        return wallet.available(self.user.id), wallet.held(self.user.id)


@pytest.mark.parametrize("attempt", range(3))
def test_two_payments_at_once_one_succeeds_and_the_balance_stays_positive(attempt):
    stack = Stack()
    requests = [stack.request("a"), stack.request("b")]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(stack.payments.pay, requests))
    assert sorted(p.status.value for p in results) == ["COMPLETED", "REJECTED"]
    assert stack.balances() == (Decimal("397.50"), Decimal("0.00"))


def test_biller_refusal_releases_the_hold_once():
    stack = Stack()
    stack.biller.refuse_with = "E42 refused"
    payment = stack.payments.pay(stack.request("refused", "350.00"))
    stack.payments.resolve(payment.id, paid=False)  # the same answer again
    assert payment.status.value == "REFUNDED"
    assert stack.balances() == (Decimal("1000.00"), Decimal("0.00"))
    releases = [e for e in stack.wallet.history(stack.user.id) if e.entry_type == "HOLD_RELEASE"]
    assert len(releases) == 1


def test_two_support_approvals_at_once_refund_once():
    stack = Stack()
    paid = stack.payments.pay(stack.request("refund", "350.00"))
    refunds = RefundService(stack.payments, stack.wallet, stack.audit, PostgresRefunds(DSN))
    item = refunds.request(stack.user.id, paid.id, "wrong meter")

    def approve(_):
        try:
            refunds.approve("support-1", item.id)
            return "approved"
        except RefundConflict:
            return "refused"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = sorted(pool.map(approve, range(2)))
    assert results == ["approved", "refused"]
    assert stack.balances() == (Decimal("1000.00"), Decimal("0.00"))
