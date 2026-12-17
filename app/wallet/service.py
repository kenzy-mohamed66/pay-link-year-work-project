import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

from app.payments.ports import InsufficientFunds

AVAILABLE, HELD = "AVAILABLE", "HELD"
PAYLINK = "PAYLINK"  # owner of the fee income


@dataclass(frozen=True)
class LedgerEntry:
    user_id: str
    entry_type: str
    bucket: str
    amount: Decimal
    payment_id: str | None = None
    created_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    agent_id: str | None = None


class WalletService:
    """In memory wallet. Balances are always computed from the ledger (FR-5)."""

    def __init__(self, commission_rate=Decimal("0.40"), audit=None):
        self.commission_rate = commission_rate
        self.audit = audit
        self.rules = None
        self._ledger = []
        self._lock = threading.RLock()

    def rate(self):
        return self.rules.commission_rate if self.rules else self.commission_rate

    def top_up(self, user_id, amount, agent_id=None):
        with self._lock:
            self._add(user_id, "TOP_UP", AVAILABLE, amount, agent_id=agent_id)

    def available(self, user_id) -> Decimal:
        return self._balance(user_id, AVAILABLE)

    def held(self, user_id) -> Decimal:
        return self._balance(user_id, HELD)

    def history(self, user_id):
        """Newest first. A hold shows once, not once per bucket."""
        with self._lock:
            return [
                e for e in reversed(self._ledger)
                if e.user_id == user_id
                and not (e.bucket == HELD and e.entry_type != "CHARGE")
            ]

    def hold(self, payment):
        # Check and write under one lock, so two payments cannot both pass.
        with self._lock:
            if self._has(payment, "HOLD"):
                return
            if payment.total > self.available(payment.customer_id):
                raise InsufficientFunds()
            user = payment.customer_id
            self._add(user, "HOLD", AVAILABLE, -payment.total, payment.id)
            self._add(user, "HOLD", HELD, payment.total, payment.id)
        self._record("HOLD", payment, payment.total)

    def release(self, payment):
        with self._lock:
            if not self._is_open(payment):
                return
            user = payment.customer_id
            self._add(user, "HOLD_RELEASE", HELD, -payment.total, payment.id)
            self._add(user, "HOLD_RELEASE", AVAILABLE, payment.total, payment.id)
        self._record("HOLD_RELEASE", payment, payment.total)

    def capture(self, payment):
        with self._lock:
            if not self._is_open(payment):
                return
            user = payment.customer_id
            self._add(user, "CHARGE", HELD, -payment.total, payment.id)
            commission, income = self._book_fee(payment)
        self._record("CHARGE", payment, payment.total)
        if payment.agent_id:
            self._record("COMMISSION", payment, commission)
        self._record("FEE_INCOME", payment, income)

    def refund(self, payment) -> bool:
        """Gives a charged payment back to the customer, once (FR-27).

        The money comes from PayLink's own account, so the ledger shows both sides.
        The agent's commission is not taken back."""
        with self._lock:
            if not self._has(payment, "CHARGE") or self._has(payment, "REFUND"):
                return False
            user = payment.customer_id
            self._add(user, "REFUND", AVAILABLE, payment.total, payment.id)
            self._add(PAYLINK, "REFUND", AVAILABLE, -payment.total, payment.id)
        self._record("REFUND", payment, payment.total)
        return True

    def _record(self, action, payment, amount):
        """Who, when (set by the audit trail) and why (the payment)."""
        if self.audit:
            details = f"{amount} EGP, payment {payment.reference}"
            self.audit.record("system", action, "payment", payment.id, details)

    def _book_fee(self, payment):
        commission = Decimal("0.00")
        if payment.agent_id:
            commission = (payment.fee * self.rate()).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            self._add(
                payment.agent_id, "COMMISSION", AVAILABLE, commission, payment.id
            )
        income = payment.fee - commission
        self._add(PAYLINK, "FEE_INCOME", AVAILABLE, income, payment.id)
        return commission, income

    def _is_open(self, payment):
        """Held, and not yet captured or released."""
        return self._has(payment, "HOLD") and not (
            self._has(payment, "CHARGE") or self._has(payment, "HOLD_RELEASE")
        )

    def _has(self, payment, entry_type):
        return any(
            e.payment_id == payment.id and e.entry_type == entry_type
            for e in self._ledger
        )

    def _add(self, user_id, entry_type, bucket, amount,
             payment_id=None, agent_id=None):
        self._ledger.append(
            LedgerEntry(
                user_id, entry_type, bucket, amount, payment_id,
                agent_id=agent_id,
            )
        )

    def _balance(self, user_id, bucket):
        with self._lock:
            return sum(
                (
                    e.amount
                    for e in self._ledger
                    if e.user_id == user_id and e.bucket == bucket
                ),
                Decimal("0"),
            )
