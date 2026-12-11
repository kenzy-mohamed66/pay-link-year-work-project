"""PostgreSQL integration tests: catalog and payments against a real database.

Run:  TEST_DATABASE_URL=postgresql://... pytest tests/db
Skipped automatically when no database URL is set.
"""
import os
from decimal import Decimal
from uuid import uuid4

import pytest

pytest.importorskip("psycopg")

DSN = os.getenv("TEST_DATABASE_URL") or os.getenv("DATABASE_URL")
pytestmark = pytest.mark.skipif(not DSN, reason="needs a PostgreSQL database")

from app.catalog.postgres_service import PostgresCatalogService  # noqa: E402
from app.dev_stubs import (  # noqa: E402
    AllowAll, Audit, Events, FakeBiller, FakeWallet, FixedFee,
)
from app.payments.model import Status  # noqa: E402
from app.payments.postgres_repository import PostgresPayments  # noqa: E402
from app.payments.service import (  # noqa: E402
    IdempotencyConflict, PayRequest, PaymentService,
)
from app.payments.timeout import TimeoutGateway  # noqa: E402


class Stack:
    def __init__(self):
        self.audit = Audit()
        self.catalog = PostgresCatalogService(self.audit, DSN)
        self.code = f"T{uuid4().hex[:8]}"
        self.biller_row = self.catalog.add_biller(
            "tester", self.code, "Test Biller", "REST"
        )
        self.service_row = self.catalog.add_service(
            "tester", self.biller_row.id, "Test service",
            Decimal("5"), Decimal("10000"), ["meter_number"],
        )
        self.wallet = FakeWallet()
        self.biller = FakeBiller()
        self.events = Events()

    def payments(self):
        """A new service with a new repository, like after an app restart."""
        return PaymentService(
            payments=PostgresPayments(DSN),
            catalog=self.catalog.payable,
            gateway=TimeoutGateway(self.biller, 5.0),
            wallet=self.wallet,
            fees=FixedFee(),
            fraud=AllowAll(),
            events=self.events,
            audit=self.audit,
        )

    def request(self, **changes):
        data = {
            "customer_id": str(uuid4()),
            "service_id": self.service_row.id,
            "amount": Decimal("350.00"),
            "fields": {"meter_number": "123"},
            "idempotency_key": f"key-{uuid4().hex}",
        }
        return PayRequest(**{**data, **changes})


@pytest.fixture
def stack():
    return Stack()


def names(payment):
    return [getattr(step[1], "value", step[1]) for step in payment.history]


# -- catalog ---------------------------------------------------------------


def test_catalog_create_list_and_payable(stack):
    listed = [b.id for b, _ in stack.catalog.active()]
    assert stack.biller_row.id in listed

    payable = stack.catalog.payable(stack.service_row.id)
    assert payable.biller_code == stack.code
    assert payable.is_active
    assert (payable.min_amount, payable.max_amount) == (Decimal("5"), Decimal("10000"))


def test_disabled_biller_is_hidden_and_not_payable(stack):
    stack.catalog.edit_biller("tester", stack.biller_row.id, is_active=False)

    listed = [b.id for b, _ in stack.catalog.active()]
    assert stack.biller_row.id not in listed
    assert not stack.catalog.payable(stack.service_row.id).is_active


# -- payments --------------------------------------------------------------


def test_payment_is_saved_and_read_back_with_history(stack):
    payment = stack.payments().pay(stack.request())

    stored = PostgresPayments(DSN).get(payment.id)
    assert stored.status is Status.COMPLETED
    assert stored.biller_reference == "BR-1"
    assert stored.total == Decimal("352.50")
    assert names(stored)[-3:] == ["FUNDS_HELD", "SENT_TO_BILLER", "COMPLETED"]


def test_same_key_charges_once(stack):
    """Hard case 1 against the real database."""
    service = stack.payments()
    request = stack.request()

    first = service.pay(request)
    second = stack.payments().pay(request)

    assert second.id == first.id
    assert stack.biller.calls == 1
    assert stack.wallet.captured == [first.id]


def test_same_key_with_different_data_is_a_conflict(stack):
    request = stack.request()
    stack.payments().pay(request)
    with pytest.raises(IdempotencyConflict):
        stack.payments().pay(stack.request(
            customer_id=request.customer_id,
            idempotency_key=request.idempotency_key,
            amount=Decimal("400.00"),
        ))


def test_stranded_payment_recovers_after_restart(stack):
    stack.biller.pay = lambda service, payment: None  # no answer: stays sent
    payment = stack.payments().pay(stack.request())
    assert PostgresPayments(DSN).get(payment.id).status is Status.SENT_TO_BILLER

    restarted = stack.payments()  # a fresh process
    assert restarted.recover_stranded() >= 1

    stored = PostgresPayments(DSN).get(payment.id)
    assert stored.status is Status.UNKNOWN
    assert stored.next_retry_at is not None
    assert stored.history[-1][2] == "recovered after restart"
    assert stack.wallet.holds == {payment.id: Decimal("352.50")}  # still held