from decimal import Decimal

import pytest

from app.payments.model import InvalidTransition, Status
from app.payments.service import UnknownService
from tests.payments.conftest import request


def test_successful_payment_completes_and_captures_the_hold(world):
    payment = world.service().pay(request())
    assert payment.status is Status.COMPLETED
    assert (payment.fee, payment.total) == (Decimal("2.50"), Decimal("352.50"))
    assert world.wallet.captured == [payment.id]
    assert world.events.published == ["payment.completed"]


def test_inquiry_shows_amount_fee_and_total_without_creating_a_payment(world):
    quote = world.service().inquire("electricity", {"meter_number": "123"})
    assert (quote.amount, quote.fee, quote.total) == (
        Decimal("350.00"), Decimal("2.50"), Decimal("352.50"),
    )
    assert world.payments.all() == []


def test_refusal_releases_the_hold_and_ends_refunded(world):
    world.biller.refuse_with = "E42 meter closed"
    payment = world.service().pay(request())
    assert payment.status is Status.REFUNDED
    assert payment.failure_reason == "E42 meter closed"
    assert world.wallet.available == Decimal("1000.00")
    assert world.events.published == ["payment.failed"]


def test_insufficient_funds_rejects_without_calling_the_biller(world):
    world.wallet.available = Decimal("100.00")
    payment = world.service().pay(request())
    assert payment.status is Status.REJECTED
    assert payment.failure_reason == "insufficient funds"
    assert world.biller.calls == 0


def test_fraud_failure_rejects_with_its_reason(world):
    world.fraud.reason = "account blocked"
    payment = world.service().pay(request())
    assert (payment.status, payment.failure_reason) == (Status.REJECTED, "account blocked")
    assert world.wallet.holds == {}


@pytest.mark.parametrize("amount", ["4.99", "10000.01"])
def test_amount_outside_service_limits_is_rejected(world, amount):
    payment = world.service().pay(request(amount=Decimal(amount)))
    assert payment.status is Status.REJECTED
    assert "limit" in payment.failure_reason


def test_disabled_or_unknown_service_creates_no_payment(world):
    with pytest.raises(UnknownService):
        world.service().pay(request(service_id="nope"))
    assert world.payments.all() == []


def test_failure_to_publish_an_event_does_not_undo_the_payment(world):
    world.events.broken = True
    assert world.service().pay(request()).status is Status.COMPLETED


def test_refused_transition_is_audited(world):
    service = world.service()
    payment = service.pay(request())
    with pytest.raises(InvalidTransition):
        service.resolve(payment.id, paid=False)
    assert world.audit.records[-1][1] == "INVALID_TRANSITION"


def test_every_state_change_is_audited(world):
    payment = world.service().pay(request())
    changes = [r for r in world.audit.records if r[1] == "PAYMENT_STATE"]
    assert len(changes) == len(payment.history) == 3
