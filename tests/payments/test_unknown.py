"""Hard case #2 (US-20, US-21, US-22). Times are scaled: 0.2 s stands for 10 s."""
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

import pytest

from app.payments.model import InvalidTransition, Status
from app.payments.service import UnknownService
from tests.payments.conftest import ELECTRICITY, request


@pytest.fixture
def slow(world):
    world.timeout_seconds, world.biller.delay = 0.2, 0.5
    return world


def test_slow_biller_leaves_payment_unknown_and_money_held(slow):
    payment = slow.service().pay(request())
    assert payment.status is Status.UNKNOWN
    assert slow.wallet.holds == {payment.id: Decimal("352.50")}
    assert slow.wallet.available == Decimal("647.50")
    assert slow.events.published == ["payment.unknown"]  # for reconciliation


def test_unknown_payment_cannot_be_refunded(slow):
    payment = slow.service().pay(request())
    with pytest.raises(InvalidTransition):
        payment.refund()


def test_connection_error_is_unknown_not_failed(world):
    def broken(service, payment):
        raise ConnectionError("reset")

    world.biller.pay = broken
    assert world.service().pay(request()).status is Status.UNKNOWN


def test_requery_waits_1_5_and_15_minutes_then_awaits_reconciliation(slow):
    service = slow.service()
    payment = service.pay(request())
    start = payment.next_retry_at - timedelta(minutes=1)
    assert service.run_due_retries(start) == 0
    for minutes in (1, 5, 15):
        assert payment.next_retry_at == start + timedelta(minutes=minutes)
        assert service.run_due_retries(start + timedelta(minutes=minutes)) == 1
    assert payment.retry_count == 3
    assert payment.awaiting_reconciliation
    assert payment.next_retry_at is None
    assert payment.status is Status.UNKNOWN


@pytest.mark.parametrize(
    "paid, status, available",
    [(True, Status.COMPLETED, "647.50"), (False, Status.REFUNDED, "1000.00")],
)
def test_requery_answer_resolves_the_payment(slow, paid, status, available):
    service = slow.service()
    payment = service.pay(request())
    slow.biller.requery_answer = paid
    service.run_due_retries(payment.next_retry_at)
    assert payment.status is status
    assert slow.wallet.available == Decimal(available)
    assert slow.wallet.holds == {}


def test_asynchronous_biller_stays_sent_until_the_callback(world):
    world.biller.pay = lambda service, payment: None
    service = world.service()
    payment = service.pay(request())
    assert payment.status is Status.SENT_TO_BILLER
    service.resolve(payment.id, paid=True)
    assert payment.status is Status.COMPLETED


def test_repeated_success_answer_is_ignored_and_logged(slow):
    service = slow.service()
    payment = service.pay(request())
    service.resolve(payment.id, paid=True)
    service.resolve(payment.id, paid=True)
    assert slow.wallet.captured == [payment.id]
    assert slow.audit.records[-1][1] == "DUPLICATE_ANSWER"


def test_disabling_a_biller_does_not_stop_payments_in_progress(slow):
    """US-8: a disabled service takes no new payments but old ones still resolve."""
    service = slow.service()
    payment = service.pay(request())
    slow.catalog["electricity"] = replace(ELECTRICITY, is_active=False)
    slow.biller.requery_answer = True
    service.run_due_retries(payment.next_retry_at)
    assert payment.status is Status.COMPLETED
    with pytest.raises(UnknownService):
        service.pay(request(idempotency_key="key-2"))
