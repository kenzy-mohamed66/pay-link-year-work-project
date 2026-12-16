"""Transactional outbox: an event is saved with the payment, then sent.

The broker (or any publisher) may be down: the payment still completes and the
event waits in the outbox until it can be sent (ADR 2, hard case 5).
"""
from datetime import timedelta

import pytest

from app.events import PaymentEvent
from app.payments.model import Status
from tests.payments.conftest import request


@pytest.fixture
def slow(world):
    world.timeout_seconds, world.biller.delay = 0.2, 0.5
    return world


def unsent(world):
    return [event.name for event in world.payments.unsent_events()]


def test_the_message_is_a_snapshot_of_the_payment(world):
    payment = world.service().pay(request())
    [event] = world.events.sent
    assert isinstance(event, PaymentEvent)
    assert (event.payment_id, event.status) == (payment.id, "COMPLETED")
    assert unsent(world) == []


def test_publisher_down_payment_completes_and_the_event_waits(world):
    world.events.broken = True
    service = world.service()
    payment = service.pay(request())
    assert payment.status is Status.COMPLETED
    assert world.events.published == []
    assert unsent(world) == ["payment.completed"]

    world.events.broken = False
    assert service.publish_pending() == 1
    assert world.events.published == ["payment.completed"]
    assert service.publish_pending() == 0  # sent once only


def test_waiting_events_are_sent_in_order(world):
    world.events.broken = True
    service = world.service()
    first = service.pay(request())
    world.biller.refuse_with = "E42 meter closed"
    second = service.pay(request(idempotency_key="key-2"))

    world.events.broken = False
    assert service.publish_pending() == 2
    assert [e.payment_id for e in world.events.sent] == [first.id, second.id]
    assert world.events.published == ["payment.completed", "payment.failed"]


def test_the_timer_also_sends_waiting_events(world):
    world.events.broken = True
    service = world.service()
    service.pay(request())
    world.events.broken = False
    service.run_due_retries()
    assert world.events.published == ["payment.completed"]


def test_a_rejected_payment_is_announced(world):
    world.fraud.reason = "account blocked"
    world.service().pay(request())
    assert world.events.published == ["payment.rejected"]


def test_unknown_then_unresolved_payment_is_announced(slow):
    service = slow.service()
    payment = service.pay(request())
    assert slow.events.published == ["payment.unknown"]

    start = payment.next_retry_at - timedelta(minutes=1)
    for minutes in (1, 5, 15):
        service.run_due_retries(start + timedelta(minutes=minutes))

    assert payment.awaiting_reconciliation
    assert slow.events.published == ["payment.unknown", "payment.unresolved"]
    assert slow.events.sent[-1].awaiting_reconciliation
