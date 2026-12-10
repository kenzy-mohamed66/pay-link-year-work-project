from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

from app.payments.states import STATES, InvalidTransition, Status

__all__ = ["InvalidTransition", "Payment", "Status"]


@dataclass
class Payment:
    customer_id: str = ""
    service_id: str = ""
    amount: Decimal = Decimal("0.00")
    fee: Decimal = Decimal("0.00")
    agent_id: str | None = None
    fields: dict = field(default_factory=dict)
    idempotency_key: str | None = None
    request_hash: str = ""
    key_expires_at: datetime | None = None
    status: Status = Status.INITIATED
    history: list = field(default_factory=list)
    id: str = field(default_factory=lambda: str(uuid4()))
    reference: str = field(default_factory=lambda: f"PL-{uuid4().hex[:16].upper()}")
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    biller_reference: str | None = None
    failure_reason: str | None = None
    retry_count: int = 0
    next_retry_at: datetime | None = None
    awaiting_reconciliation: bool = False

    @property
    def total(self) -> Decimal:
        return self.amount + self.fee

    def _apply(self, event, reason):
        target = getattr(STATES[self.status], event)()
        self.history.append(
            (self.status.value, target.value, reason, datetime.now(timezone.utc))
        )
        self.status = target

    def hold_funds(self, reason=""):
        self._apply("hold_funds", reason)

    def reject(self, reason=""):
        self._apply("reject", reason)

    def send(self, reason=""):
        self._apply("send", reason)

    def confirm(self, reason=""):
        self._apply("confirm", reason)

    def refuse(self, reason=""):
        self._apply("refuse", reason)

    def time_out(self, reason=""):
        self._apply("time_out", reason)

    def refund(self, reason=""):
        self._apply("refund", reason)
