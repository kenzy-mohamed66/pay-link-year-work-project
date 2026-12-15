"""State pattern: one class per payment state.

A state overrides only the events it accepts. Every other event falls through
to PaymentState and is refused, so a new event is closed by default.
"""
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


class PaymentState:
    status: Status

    def _refused(self, event):
        raise InvalidTransition(f"cannot {event} a {self.status.value} payment")

    def hold_funds(self) -> Status:
        self._refused("hold_funds")

    def reject(self) -> Status:
        self._refused("reject")

    def send(self) -> Status:
        self._refused("send")

    def confirm(self) -> Status:
        self._refused("confirm")

    def refuse(self) -> Status:
        self._refused("refuse")

    def time_out(self) -> Status:
        self._refused("time_out")

    def refund(self) -> Status:
        self._refused("refund")


class Initiated(PaymentState):
    status = Status.INITIATED

    def hold_funds(self):
        return Status.FUNDS_HELD

    def reject(self):
        return Status.REJECTED


class FundsHeld(PaymentState):
    status = Status.FUNDS_HELD

    def send(self):
        return Status.SENT_TO_BILLER


class SentToBiller(PaymentState):
    status = Status.SENT_TO_BILLER

    def confirm(self):
        return Status.COMPLETED

    def refuse(self):
        return Status.FAILED

    def time_out(self):
        return Status.UNKNOWN


class Unknown(PaymentState):
    """Has no refund event: money moves only after confirm or refuse."""

    status = Status.UNKNOWN

    def confirm(self):
        return Status.COMPLETED

    def refuse(self):
        return Status.FAILED


class Failed(PaymentState):
    status = Status.FAILED

    def refund(self):
        return Status.REFUNDED


class Completed(PaymentState):
    status = Status.COMPLETED


class Rejected(PaymentState):
    status = Status.REJECTED


class Refunded(PaymentState):
    status = Status.REFUNDED


STATES = {
    state.status: state()
    for state in (
        Initiated, FundsHeld, SentToBiller, Unknown,
        Failed, Completed, Rejected, Refunded,
    )
}
