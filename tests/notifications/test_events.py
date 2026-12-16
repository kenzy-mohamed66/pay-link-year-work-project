"""Observer pattern: the event bus (subject) tells every observer, whatever the others do."""
from decimal import Decimal

import pytest

from app.events import PAYMENT_COMPLETED, PAYMENT_FAILED, EventBus, Observer
from app.payments.model import Payment


def payment():
    return Payment(customer_id="sara", amount=Decimal("10.00"))


class Recorder:
    """A concrete observer that remembers what it was told."""

    def __init__(self, label, seen):
        self.label, self.seen = label, seen

    def update(self, name, payment):
        self.seen.append((self.label, name))


class Broken:
    def update(self, name, payment):
        raise RuntimeError("observer down")


def test_a_recorder_is_an_observer():
    assert isinstance(Recorder("a", []), Observer)


def test_every_observer_of_an_event_is_told_in_order():
    bus, seen = EventBus(), []
    bus.subscribe(PAYMENT_COMPLETED, Recorder("a", seen))
    bus.subscribe(PAYMENT_COMPLETED, Recorder("b", seen))
    bus.publish(PAYMENT_COMPLETED, payment())
    assert seen == [("a", PAYMENT_COMPLETED), ("b", PAYMENT_COMPLETED)]


def test_observers_only_hear_their_own_event():
    bus, seen = EventBus(), []
    bus.subscribe(PAYMENT_FAILED, Recorder("a", seen))
    bus.publish(PAYMENT_COMPLETED, payment())
    assert seen == []


def test_a_broken_observer_does_not_stop_the_others():
    bus, seen = EventBus(), []
    bus.subscribe(PAYMENT_COMPLETED, Broken())
    bus.subscribe(PAYMENT_COMPLETED, Recorder("a", seen))
    bus.publish(PAYMENT_COMPLETED, payment())
    assert seen == [("a", PAYMENT_COMPLETED)]


def test_an_unsubscribed_observer_is_no_longer_told():
    bus, seen = EventBus(), []
    recorder = Recorder("a", seen)
    bus.subscribe(PAYMENT_COMPLETED, recorder)
    bus.unsubscribe(PAYMENT_COMPLETED, recorder)
    bus.publish(PAYMENT_COMPLETED, payment())
    assert seen == []


def test_unsubscribing_an_unknown_observer_is_harmless():
    EventBus().unsubscribe(PAYMENT_COMPLETED, Recorder("a", []))


def test_subscribing_twice_tells_the_observer_once():
    bus, seen = EventBus(), []
    recorder = Recorder("a", seen)
    bus.subscribe(PAYMENT_COMPLETED, recorder)
    bus.subscribe(PAYMENT_COMPLETED, recorder)
    bus.publish(PAYMENT_COMPLETED, payment())
    assert seen == [("a", PAYMENT_COMPLETED)]


def test_an_observer_may_unsubscribe_while_being_told():
    bus, seen = EventBus(), []

    class Once:
        def update(self, name, p):
            seen.append("once")
            bus.unsubscribe(name, self)

    bus.subscribe(PAYMENT_COMPLETED, Once())
    bus.subscribe(PAYMENT_COMPLETED, Recorder("a", seen))
    bus.publish(PAYMENT_COMPLETED, payment())
    bus.publish(PAYMENT_COMPLETED, payment())
    assert seen == ["once", ("a", PAYMENT_COMPLETED), ("a", PAYMENT_COMPLETED)]


def test_a_misspelt_event_name_is_refused():
    with pytest.raises(ValueError):
        EventBus().subscribe("payment.complted", Recorder("a", []))


def test_an_object_without_update_is_refused():
    with pytest.raises(TypeError):
        EventBus().subscribe(PAYMENT_COMPLETED, object())
