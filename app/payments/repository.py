
"""In-memory store. The database version must keep the same guarantees:
add() is atomic per (customer, key), lock() serialises changes to a payment, and
save(payment, events) stores the payment and its events together (the outbox).
"""
import logging
import threading
from collections import defaultdict

log = logging.getLogger(__name__)


class DuplicateKey(Exception):
    def __init__(self, existing):
        super().__init__("idempotency key already used")
        self.existing = existing


class InMemoryPayments:
    def __init__(self):
        self._by_id = {}
        self._by_key = {}
        self._by_customer = defaultdict(dict)
        self._guard = threading.Lock()
        self._locks = defaultdict(threading.RLock)
        self._outbox = []  # [event, sent]
        self._relay = threading.Lock()

    def add(self, payment):
        key = (payment.customer_id, payment.idempotency_key)

        with self._guard:
            existing = self._by_key.get(key)

            if existing and existing.key_expires_at > payment.created_at:
                raise DuplicateKey(existing)

            self._by_key[key] = payment
            self._by_id[payment.id] = payment
            self._by_customer[payment.customer_id][payment.id] = payment

    def save(self, payment, events=()):
        with self._guard:
            self._by_id[payment.id] = payment
            self._by_customer[payment.customer_id][payment.id] = payment
            self._outbox.extend([event, False] for event in events)

    def unsent_events(self):
        return [event for event, sent in self._outbox if not sent]

    def relay_events(self, publish, limit=100) -> int:
        """Publish unsent events in order; stop at the first failure."""
        sent = 0

        with self._relay:
            for entry in [e for e in self._outbox if not e[1]][:limit]:
                try:
                    publish(entry[0].name, entry[0])
                except Exception:
                    log.warning(
                        "event %s not sent, will retry",
                        entry[0].name,
                        exc_info=True,
                    )
                    break

                entry[1] = True
                sent += 1

        return sent

    def get(self, payment_id):
        return self._by_id.get(payment_id)

    def all(self):
        with self._guard:
            return list(self._by_id.values())

    def for_customer(self, customer_id):
        """Return only the payments belonging to one customer."""
        with self._guard:
            return list(
                self._by_customer.get(customer_id, {}).values()
            )

    def sent_without_answer(self):
        return [
            p for p in self.all()
            if p.status.value == "SENT_TO_BILLER"
        ]

    def due_for_retry(self, now):
        return [
            p for p in self.all()
            if p.next_retry_at and p.next_retry_at <= now
        ]

    def lock(self, payment_id):
        with self._guard:
            return self._locks[payment_id]
