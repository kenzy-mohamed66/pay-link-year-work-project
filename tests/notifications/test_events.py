"""Observer pattern: the event bus tells every observer, whatever the others do."""
from decimal import Decimal

from app.events import EventBus
from app.payments.model import Payment


def payment():
    return Payment(customer_id="sara", amount=Decimal("10.00"))


def test_every_observer_of_an_event_is_told():
    bus, seen = EventBus(), []
    bus.subscribe("payment.completed", lambda name, p: seen.append(("a", name)))
    bus.subscribe("payment.completed", lambda name, p: seen.append(("b", name)))
    bus.publish("payment.completed", payment())
    assert seen == [("a", "payment.completed"), ("b", "payment.completed")]


def test_observers_only_hear_their_own_event():
    bus, seen = EventBus(), []
    bus.subscribe("payment.failed", lambda name, p: seen.append(name))
    bus.publish("payment.completed", payment())
    assert seen == []


def test_a_broken_observer_does_not_stop_the_others():
    bus, seen = EventBus(), []

    def broken(name, p):
        raise RuntimeError("observer down")

    bus.subscribe("payment.completed", broken)
    bus.subscribe("payment.completed", lambda name, p: seen.append(name))
    bus.publish("payment.completed", payment())
    assert seen == ["payment.completed"]
