"""Refund of a completed payment (FR-27, US-39, US-40).

A refund is a separate request, not a state change: the payment stays Completed.
Only a support employee's approval moves money, through new ledger entries."""
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

from app.payments.model import Status

OPEN = ("PENDING", "APPROVED")  # a payment can have only one of these at a time


class RefundError(Exception):
    pass


class RefundNotFound(RefundError):
    pass


class NotYourPayment(RefundError):
    pass


class DuplicateRefund(RefundError):
    pass


class RefundConflict(RefundError):
    pass


@dataclass
class RefundRequest:
    payment_id: str
    customer_id: str
    amount: Decimal
    reason: str
    status: str = "PENDING"
    decided_by: str | None = None
    decision_reason: str | None = None
    id: str = field(default_factory=lambda: str(uuid4()))
    requested_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    decided_at: datetime | None = None


class MemoryRefunds:
    def __init__(self):
        self._items = {}
        self._lock = threading.Lock()

    def add(self, item):
        with self._lock:
            if any(
                r.payment_id == item.payment_id and r.status in OPEN
                for r in self._items.values()
            ):
                raise DuplicateRefund("this payment already has a refund request")
            self._items[item.id] = item

    def get(self, request_id):
        return self._items.get(request_id)

    def decide(self, request_id, status, actor, reason):
        """Moves a PENDING request to its final status. None if it was not pending."""
        with self._lock:
            item = self._items.get(request_id)
            if item is None or item.status != "PENDING":
                return None
            item.status, item.decided_by = status, actor
            item.decision_reason = reason or None
            item.decided_at = datetime.now(timezone.utc)
            return item

    def listing(self, customer_id=None, status=None):
        """Newest first."""
        return [
            r
            for r in sorted(self._items.values(), key=lambda r: r.requested_at, reverse=True)
            if (customer_id is None or r.customer_id == customer_id)
            and (status is None or r.status == status)
        ]


class RefundService:
    def __init__(self, payments, wallet, audit, store):
        self.payments, self.wallet, self.audit, self.store = (
            payments, wallet, audit, store,
        )

    def request(self, customer_id, payment_id, reason) -> RefundRequest:
        payment = self.payments.get(payment_id)  # raises PaymentNotFound
        if payment.customer_id != customer_id:
            raise NotYourPayment("this is not your payment")
        if payment.status is not Status.COMPLETED:
            raise RefundError(
                "only completed payments can be refunded; "
                f"this one is {payment.status.value}"
            )
        item = RefundRequest(payment.id, customer_id, payment.total, reason)
        self.store.add(item)
        self.audit.record(customer_id, "REFUND_REQUESTED", "refund", item.id, reason)
        return item

    def approve(self, actor, request_id) -> RefundRequest:
        item = self._decide(actor, request_id, "APPROVED")
        # The decision is claimed first, so two approvals cannot both pay. The
        # wallet also pays a payment only once.
        self.wallet.refund(self.payments.get(item.payment_id))
        self.audit.record(actor, "REFUND_APPROVED", "refund", item.id, f"{item.amount} EGP")
        return item

    def reject(self, actor, request_id, reason) -> RefundRequest:
        item = self._decide(actor, request_id, "REJECTED", reason)
        self.audit.record(actor, "REFUND_REJECTED", "refund", item.id, reason)
        return item

    def mine(self, customer_id):
        return self.store.listing(customer_id=customer_id)

    def waiting(self, status="PENDING"):
        return self.store.listing(status=status)

    def _decide(self, actor, request_id, status, reason=""):
        if self.store.get(request_id) is None:
            raise RefundNotFound("refund request not found")
        item = self.store.decide(request_id, status, actor, reason)
        if item is None:
            raise RefundConflict("this request was already decided")
        return item
