"""Observer pattern: a subject (EventBus) announces payment events, observers react.

Payment Processing publishes and does not know who listens. Notifications (and
later Reconciliation) subscribe their observers in app/wiring.py.
"""
import logging
from collections import defaultdict
from typing import Protocol, runtime_checkable

log = logging.getLogger(__name__)

PAYMENT_COMPLETED = "payment.completed"
PAYMENT_FAILED = "payment.failed"
PAYMENT_EVENTS = (PAYMENT_COMPLETED, PAYMENT_FAILED)


@runtime_checkable
class Observer(Protocol):
    """Anything told about an event. update must not undo the payment."""

    def update(self, name: str, payment) -> None: ...


class EventBus:
    """The subject. Matches the Events port of Payment Processing:
    publish(name, payment)."""

    def __init__(self, events=PAYMENT_EVENTS):
        self.events = frozenset(events)
        self._observers = defaultdict(list)

    def subscribe(self, name: str, observer: Observer) -> None:
        if name not in self.events:  # a typo would otherwise listen to nothing
            raise ValueError(f"unknown event {name!r}")
        if not isinstance(observer, Observer):
            raise TypeError(f"{observer!r} has no update(name, payment)")
        if observer not in self._observers[name]:
            self._observers[name].append(observer)

    def unsubscribe(self, name: str, observer: Observer) -> None:
        if observer in self._observers.get(name, []):
            self._observers[name].remove(observer)

    def publish(self, name: str, payment) -> None:
        # A copy, so an observer may unsubscribe while being told.
        for observer in list(self._observers.get(name, [])):
            try:
                observer.update(name, payment)
            except Exception:  # one broken observer must not silence the others
                log.exception("observer %r failed for %s", observer, name)
