"""Stand-ins for the other members' modules, for tests and local runs.

Replace each one in app/wiring.py when the real module is merged.
"""
import threading
import time
from decimal import Decimal

from app.payments.ports import BillerRefused, InsufficientFunds


class FakeWallet:
    """One shared balance. The real wallet has one per customer."""

    def __init__(self, balance="1000.00"):
        self.available = Decimal(balance)
        self.holds = {}
        self.captured = []
        self._lock = threading.Lock()

    def hold(self, payment):
        with self._lock:
            if payment.total > self.available:
                raise InsufficientFunds()
            self.available -= payment.total
            self.holds[payment.id] = payment.total

    def capture(self, payment):
        if self.holds.pop(payment.id, None) is not None:
            self.captured.append(payment.id)

    def release(self, payment):
        self.available += self.holds.pop(payment.id, Decimal("0"))


class FakeBiller:
    def __init__(self, delay=0.0, refuse_with=None, bill="350.00"):
        self.delay, self.refuse_with = delay, refuse_with
        self.bill = Decimal(bill)
        self.calls = 0
        self.requery_answer = None

    def inquire(self, service, fields):
        return self.bill

    def pay(self, service, payment):
        self.calls += 1
        time.sleep(self.delay)
        if self.refuse_with:
            raise BillerRefused(self.refuse_with)
        return f"BR-{self.calls}"

    def query(self, service, payment):
        return self.requery_answer


class FixedFee:
    def fee_for(self, service, amount):
        return Decimal("2.50")


class AllowAll:
    reason = None

    def check(self, payment):
        return self.reason


class Events:
    def __init__(self):
        self.published = []  # event names
        self.sent = []  # the PaymentEvent messages
        self.broken = False

    def publish(self, name, event):
        if self.broken:
            raise RuntimeError("event bus down")
        self.published.append(name)
        self.sent.append(event)


class Audit:
    def __init__(self):
        self.records = []

    def record(self, actor, action, entity_type, entity_id, details=""):
        self.records.append((actor, action, entity_type, entity_id, details))
