"""In-memory store. The database version must keep the same two guarantees:
add() is atomic per (customer, key), and lock() serialises changes to a payment.
"""
import threading
from collections import defaultdict


class DuplicateKey(Exception):
    def __init__(self, existing):
        super().__init__("idempotency key already used")
        self.existing = existing


class InMemoryPayments:
    def __init__(self):
        self._by_id = {}
        self._by_key = {}
        self._guard = threading.Lock()
        self._locks = defaultdict(threading.RLock)

    def add(self, payment):
        key = (payment.customer_id, payment.idempotency_key)
        with self._guard:
            existing = self._by_key.get(key)
            if existing and existing.key_expires_at > payment.created_at:
                raise DuplicateKey(existing)
            self._by_key[key] = payment
            self._by_id[payment.id] = payment

    def save(self, payment):
        self._by_id[payment.id] = payment

    def get(self, payment_id):
        return self._by_id.get(payment_id)

    def all(self):
        return list(self._by_id.values())

    def sent_without_answer(self):
        return [p for p in self.all() if p.status.value == "SENT_TO_BILLER"]

    def due_for_retry(self, now):
        return [p for p in self.all() if p.next_retry_at and p.next_retry_at <= now]


    def lock(self, payment_id):
        with self._guard:
            return self._locks[payment_id]
