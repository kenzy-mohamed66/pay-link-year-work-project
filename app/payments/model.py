from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum


class Status(Enum):
    INITIATED = "INITIATED"
    FUNDS_HELD = "FUNDS_HELD"
    SENT_TO_BILLER = "SENT_TO_BILLER"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    UNKNOWN = "UNKNOWN"
    REJECTED = "REJECTED"
    REFUNDED = "REFUNDED"


class InvalidTransition(Exception):
    pass


@dataclass
class Payment:
    status: Status = Status.INITIATED
    history: list = field(default_factory=list)

    def _move(self, event, allowed_from, target, reason):
        if self.status not in allowed_from:
            raise InvalidTransition(f"cannot {event} a {self.status.value} payment")
        self.history.append(
            (self.status.value, target.value, reason, datetime.now(timezone.utc))
        )
        self.status = target

    def hold_funds(self, reason=""):
        self._move("hold_funds", [Status.INITIATED], Status.FUNDS_HELD, reason)

    def reject(self, reason=""):
        self._move("reject", [Status.INITIATED], Status.REJECTED, reason)

    def send(self, reason=""):
        self._move("send", [Status.FUNDS_HELD], Status.SENT_TO_BILLER, reason)

    def confirm(self, reason=""):
        allowed = [Status.SENT_TO_BILLER, Status.UNKNOWN]
        self._move("confirm", allowed, Status.COMPLETED, reason)

    def refuse(self, reason=""):
        allowed = [Status.SENT_TO_BILLER, Status.UNKNOWN]
        self._move("refuse", allowed, Status.FAILED, reason)

    def time_out(self, reason=""):
        self._move("time_out", [Status.SENT_TO_BILLER], Status.UNKNOWN, reason)

    def refund(self, reason=""):
        self._move("refund", [Status.FAILED], Status.REFUNDED, reason)
