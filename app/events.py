"""Payment events and the Observer pattern.

A subject (EventBus) announces payment events, observers react. Payment
Processing does not know who listens: Notifications and Reconciliation
subscribe their observers, in process (app/wiring.py) or in their RabbitMQ
worker (app/worker.py).

PaymentEvent is the message itself: a snapshot of the payment that can travel
through the broker as JSON.
"""
import json
import logging
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Protocol, runtime_checkable
from uuid import uuid4

log = logging.getLogger(__name__)

PAYMENT_COMPLETED = "payment.completed"  # the biller took it, money captured
PAYMENT_FAILED = "payment.failed"  # the biller refused it, money returned
PAYMENT_REJECTED = "payment.rejected"  # stopped before the biller (fraud, funds)
PAYMENT_UNKNOWN = "payment.unknown"  # no answer from the biller yet
PAYMENT_UNRESOLVED = "payment.unresolved"  # retries used up, waits for settlement
PAYMENT_EVENTS = (
    PAYMENT_COMPLETED, PAYMENT_FAILED, PAYMENT_REJECTED, PAYMENT_UNKNOWN,
    PAYMENT_UNRESOLVED,
)

MONEY = ("amount", "fee")
TIMES = ("created_at", "occurred_at")


def utc_now():
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class PaymentEvent:
    """What other modules learn about a payment. version changes only when a
    field is removed or changes meaning."""

    name: str
    payment_id: str
    reference: str
    customer_id: str
    service_id: str
    status: str
    amount: Decimal
    fee: Decimal
    failure_reason: str | None
    biller_reference: str | None
    awaiting_reconciliation: bool
    created_at: datetime  # when the payment was made
    occurred_at: datetime = field(default_factory=utc_now)
    event_id: str = field(default_factory=lambda: str(uuid4()))
    version: int = 1

    @classmethod
    def of(cls, name, payment):
        return cls(
            name=name,
            payment_id=payment.id,
            reference=payment.reference,
            customer_id=payment.customer_id,
            service_id=payment.service_id,
            status=payment.status.value,
            amount=payment.amount,
            fee=payment.fee,
            failure_reason=payment.failure_reason,
            biller_reference=payment.biller_reference,
            awaiting_reconciliation=payment.awaiting_reconciliation,
            created_at=payment.created_at,
        )

    def to_dict(self) -> dict:
        data = asdict(self)
        for name in MONEY:
            data[name] = str(data[name])  # never a float
        for name in TIMES:
            data[name] = data[name].isoformat()
        return data

    @classmethod
    def from_dict(cls, data: dict):
        data = dict(data)
        for name in MONEY:
            data[name] = Decimal(data[name])
        for name in TIMES:
            data[name] = datetime.fromisoformat(data[name])
        return cls(**data)

    def to_json(self) -> str:
        return json.dumps(self.to_dict())

    @classmethod
    def from_json(cls, text):
        return cls.from_dict(json.loads(text))


@runtime_checkable
class Observer(Protocol):
    """Anything told about an event. update must not undo the payment."""

    def update(self, name: str, event: PaymentEvent) -> None: ...


class EventBus:
    """The subject. Matches the Events port of Payment Processing:
    publish(name, event)."""

    def __init__(self, events=PAYMENT_EVENTS):
        self.events = frozenset(events)
        self._observers = defaultdict(list)

    def subscribe(self, name: str, observer: Observer) -> None:
        if name not in self.events:  # a typo would otherwise listen to nothing
            raise ValueError(f"unknown event {name!r}")
        if not isinstance(observer, Observer):
            raise TypeError(f"{observer!r} has no update(name, event)")
        if observer not in self._observers[name]:
            self._observers[name].append(observer)

    def unsubscribe(self, name: str, observer: Observer) -> None:
        if observer in self._observers.get(name, []):
            self._observers[name].remove(observer)

    def publish(self, name: str, event) -> int:
        """Tell every observer. Returns how many failed, so a broker worker
        can ask for the message again."""
        failed = 0
        # A copy, so an observer may unsubscribe while being told.
        for observer in list(self._observers.get(name, [])):
            try:
                observer.update(name, event)
            except Exception:  # one broken observer must not silence the others
                log.exception("observer %r failed for %s", observer, name)
                failed += 1
        return failed
