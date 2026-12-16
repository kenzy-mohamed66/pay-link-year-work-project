"""FR-22, FR-23 and hard cases #3 (message) and #5 (SMS provider down)."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.dev_stubs import Audit
from app.events import PAYMENT_COMPLETED, PAYMENT_FAILED, EventBus, PaymentEvent
from app.notifications.service import (
    ChannelNotifier,
    MemoryNotifications,
    NotificationService,
)
from app.payments.model import Payment, Status
from tests.payments.conftest import World, request

T0 = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)


class Provider:
    def __init__(self):
        self.down, self.sent = False, []

    def send(self, user_id, message):
        if self.down:
            raise ConnectionError("provider down")
        self.sent.append((user_id, message))


class Notes:
    def __init__(self):
        self.sms, self.push, self.audit = Provider(), Provider(), Audit()
        self.service = NotificationService(
            MemoryNotifications(), {"SMS": self.sms, "PUSH": self.push},
            self.audit, now=lambda: T0,
        )
        self.bus = EventBus()
        self.notifiers = self.service.attach(self.bus)

    def by_channel(self, payment_id=None):
        found = self.service.for_user("sara")
        return {n.channel: n for n in found}


@pytest.fixture
def notes():
    return Notes()


def announce(notes, name, payment):
    notes.bus.publish(name, PaymentEvent.of(name, payment))


def bill():
    return Payment(customer_id="sara", amount=Decimal("350.00"), fee=Decimal("2.50"))


def test_completed_payment_sends_an_sms_and_a_push(notes):
    payment = bill()
    announce(notes, PAYMENT_COMPLETED, payment)
    for provider in (notes.sms, notes.push):
        [(user, message)] = provider.sent
        assert user == "sara"
        assert payment.reference in message and "350.00" in message
    assert {n.status for n in notes.service.for_payment(payment.id)} == {"SENT"}


def test_failed_payment_message_has_the_reason(notes):
    payment = bill()
    payment.failure_reason = "E42 meter closed"
    announce(notes, PAYMENT_FAILED, payment)
    assert "E42 meter closed" in notes.sms.sent[0][1]


def test_unknown_events_send_nothing(notes):
    ChannelNotifier(notes.service, "SMS").update(
        "payment.something", PaymentEvent.of("payment.something", bill())
    )
    assert notes.service.for_user("sara") == []
    assert notes.sms.sent == []


def test_the_same_event_delivered_twice_sends_each_message_once(notes):
    event = PaymentEvent.of(PAYMENT_COMPLETED, bill())
    notes.bus.publish(PAYMENT_COMPLETED, event)
    notes.bus.publish(PAYMENT_COMPLETED, event)  # a broker may deliver it again
    assert len(notes.sms.sent) == len(notes.push.sent) == 1
    assert len(notes.service.for_payment(event.payment_id)) == 2


def test_attach_gives_one_observer_per_channel(notes):
    assert sorted(n.channel for n in notes.notifiers) == ["PUSH", "SMS"]
    assert all(n.service is notes.service for n in notes.notifiers)


def test_a_channel_that_breaks_does_not_stop_the_other_channels(notes):
    class StoreThatLosesSms(MemoryNotifications):
        def add(self, notification):
            if notification.channel == "SMS":
                raise RuntimeError("database refused the SMS row")
            return super().add(notification)

    notes.service.store = StoreThatLosesSms()
    announce(notes, PAYMENT_COMPLETED, bill())
    assert notes.sms.sent == []
    assert len(notes.push.sent) == 1  # Push is its own observer, so it still goes


def test_detach_stops_the_notifications(notes):
    notes.service.detach(notes.bus, notes.notifiers)
    announce(notes, PAYMENT_COMPLETED, bill())
    assert notes.sms.sent == notes.push.sent == []
    assert notes.service.for_user("sara") == []


def test_a_new_channel_is_only_a_new_provider():
    email, audit = Provider(), Audit()
    service = NotificationService(
        MemoryNotifications(), {"EMAIL": email}, audit, now=lambda: T0
    )
    bus = EventBus()
    service.attach(bus)
    bus.publish(PAYMENT_COMPLETED, PaymentEvent.of(PAYMENT_COMPLETED, bill()))
    assert len(email.sent) == 1


def test_sms_that_fails_is_retried_and_stops_at_the_first_success(notes):
    notes.sms.down = True
    payment = bill()
    announce(notes, PAYMENT_COMPLETED, payment)
    sms = notes.by_channel()["SMS"]
    assert (sms.status, sms.attempts) == ("PENDING", 1)

    notes.sms.down = False
    assert notes.service.run_due(sms.next_attempt_at) == 1
    assert (sms.status, sms.attempts, len(notes.sms.sent)) == ("SENT", 2, 1)
    assert notes.service.run_due(T0 + timedelta(days=1)) == 0


def test_retry_waits_until_it_is_due(notes):
    notes.sms.down = True
    announce(notes, PAYMENT_COMPLETED, bill())
    sms = notes.by_channel()["SMS"]
    assert notes.service.run_due(sms.next_attempt_at - timedelta(seconds=1)) == 0
    assert sms.attempts == 1


def test_hard_case_5_payment_completes_sms_retried_then_undelivered():
    notes, world = Notes(), World()
    world.events = notes.bus
    notes.sms.down = True
    service = world.service()

    payment = service.pay(request())
    other = service.pay(request(idempotency_key="key-2"))  # not held back by the SMS retries

    assert payment.status is Status.COMPLETED and other.status is Status.COMPLETED
    assert world.wallet.captured == [payment.id, other.id]
    by_channel = {n.channel: n for n in notes.service.for_payment(payment.id)}
    assert by_channel["PUSH"].status == "SENT"  # the push is still sent
    sms = by_channel["SMS"]
    while sms.status == "PENDING":
        assert notes.service.run_due(sms.next_attempt_at) >= 1
    assert (sms.status, sms.attempts) == ("UNDELIVERED", 4)  # first try + 3 retries
    tries = [r for r in notes.audit.records
             if r[1] == "NOTIFICATION_ATTEMPT" and r[3] == sms.id]
    assert len(tries) == 4  # every attempt is recorded
    assert payment.status is Status.COMPLETED


def test_hard_case_3_refusal_tells_the_customer_the_reason():
    notes, world = Notes(), World()
    world.events = notes.bus
    world.biller.refuse_with = "E42 meter closed"

    payment = world.service().pay(request())

    assert payment.status is Status.REFUNDED
    for provider in (notes.sms, notes.push):
        assert "E42 meter closed" in provider.sent[0][1]
