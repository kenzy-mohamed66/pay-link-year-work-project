"""What Payment Processing needs from other modules. Agree these with the team."""
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol


class InsufficientFunds(Exception):
    pass


class BillerRefused(Exception):
    """The biller definitely did NOT take the payment."""


@dataclass(frozen=True)
class Service:
    """What Payment Processing reads from the Biller Catalog."""

    id: str
    biller_code: str
    min_amount: Decimal
    max_amount: Decimal
    is_active: bool = True
    service_code: str = ""
    input_fields: tuple[str, ...] = ()


class Wallet(Protocol):  # Member 1. Each call must be safe to repeat per payment.
    def hold(self, payment) -> None: ...  # raises InsufficientFunds, atomic
    def capture(self, payment) -> None: ...  # charge, fee income, commission
    def release(self, payment) -> None: ...


class BillerGateway(Protocol):  # Member 3
    def inquire(self, service: Service, fields: dict) -> Decimal: ...

    # Returns the biller reference, or None if only "accepted" (TopUpNet).
    def pay(self, service: Service, payment) -> str | None: ...

    # True = paid, False = not paid, None = still no answer.
    def query(self, service: Service, payment) -> bool | None: ...


class Fees(Protocol):  # Member 4
    def fee_for(self, service: Service, amount: Decimal) -> Decimal: ...


class FraudChecks(Protocol):  # Member 1
    def check(self, payment) -> str | None: ...  # the rejection reason, or None


class Events(Protocol):  # Member 4
    def publish(self, name: str, payment) -> None: ...


class AuditTrail(Protocol):
    def record(self, actor, action, entity_type, entity_id, details="") -> None: ...
