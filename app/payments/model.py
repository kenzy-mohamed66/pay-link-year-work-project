from dataclasses import dataclass, field
from datetime import datetime, timezone

from app.payments.states import STATES, InvalidTransition, Status

__all__ = ["InvalidTransition", "Payment", "Status"]


@dataclass
class Payment:
    status: Status = Status.INITIATED
    history: list = field(default_factory=list)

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
