"""Payment orchestration (brief 2.2): check, hold, call the biller, settle."""
import hashlib
import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.events import (
    PAYMENT_COMPLETED,
    PAYMENT_FAILED,
    PAYMENT_REJECTED,
    PAYMENT_UNKNOWN,
    PAYMENT_UNRESOLVED,
    PaymentEvent,
)
from app.payments.model import InvalidTransition, Payment, Status
from app.payments.ports import BillerRefused, InsufficientFunds
from app.payments.repository import DuplicateKey

log = logging.getLogger(__name__)


class MissingKey(Exception):
    pass


class IdempotencyConflict(Exception):
    pass


class UnknownService(Exception):
    pass


class PaymentNotFound(Exception):
    pass


@dataclass(frozen=True)
class PayRequest:
    customer_id: str
    service_id: str
    amount: Decimal
    idempotency_key: str
    fields: dict = field(default_factory=dict)
    agent_id: str | None = None

    def fingerprint(self) -> str:
        amount = str(self.amount.quantize(Decimal("0.01")))
        body = [self.service_id, amount, self.fields, self.agent_id]
        return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


@dataclass(frozen=True)
class Quote:
    amount: Decimal
    fee: Decimal

    @property
    def total(self):
        return self.amount + self.fee


class PaymentService:
    """events is the publisher (the in-process EventBus or RabbitMQ). Events are
    never published directly: each one is saved with the payment (the outbox)
    and sent by publish_pending(), so a publisher outage loses nothing."""

    def __init__(
        self, payments, catalog, gateway, wallet, fees, fraud, events, audit,
        key_hours=24, retry_minutes=(1, 5, 15),
    ):
        self.payments, self.catalog, self.gateway = payments, catalog, gateway
        self.wallet, self.fees, self.fraud = wallet, fees, fraud
        self.events, self.audit = events, audit
        self.key_life = timedelta(hours=key_hours)
        self.retry_delays = [timedelta(minutes=m) for m in retry_minutes]

    # -- queries ---------------------------------------------------------

    def inquire(self, service_id, fields) -> Quote:
        service = self._service(service_id)
        amount = self.gateway.inquire(service, fields)
        return Quote(amount, self.fees.fee_for(service, amount))

    def get(self, payment_id) -> Payment:
        payment = self.payments.get(payment_id)
        if payment is None:
            raise PaymentNotFound(payment_id)
        return payment

    # -- paying ----------------------------------------------------------

    def pay(self, request: PayRequest) -> Payment:
        if not request.idempotency_key:
            raise MissingKey("an idempotency key is required")
        service = self._service(request.service_id)
        now = datetime.now(timezone.utc)
        payment = Payment(
            customer_id=request.customer_id,
            service_id=request.service_id,
            amount=request.amount,
            fee=self.fees.fee_for(service, request.amount),
            agent_id=request.agent_id,
            fields=request.fields,
            idempotency_key=request.idempotency_key,
            request_hash=request.fingerprint(),
            key_expires_at=now + self.key_life,
            created_at=now,
        )
        try:
            self.payments.add(payment)  # claims the key before any money moves
        except DuplicateKey as duplicate:
            if duplicate.existing.request_hash != payment.request_hash:
                raise IdempotencyConflict("key reused with different data") from None
            return duplicate.existing

        if self._hold(service, payment):
            self._send(service, payment)
        self.publish_pending()
        # The biller's answer was applied to a fresh copy, so read it again.
        return self.get(payment.id)

    def _hold(self, service, payment) -> bool:
        if not service.min_amount <= payment.amount <= service.max_amount:
            reason = (
                f"amount outside the limit {service.min_amount} to {service.max_amount}"
            )
        else:
            reason = self.fraud.check(payment)
        if not reason:
            try:
                self.wallet.hold(payment)
            except InsufficientFunds:
                reason = "insufficient funds"
        if reason:
            payment.failure_reason = reason
            self._step(payment, payment.reject, reason, announce=PAYMENT_REJECTED)
            return False
        self._step(payment, payment.hold_funds)
        return True

    
    def _send(self, service, payment):
        self._step(payment, payment.send)

        try:
            biller_reference = self.gateway.pay(service, payment)

        except BillerRefused as refusal:
            self.resolve(
                payment.id,
                paid=False,
                reason=str(refusal)
            )

        except Exception as error:
            # No clear answer: the biller may have taken the money.
            self._mark_unknown(payment, type(error).__name__)

        else:
            if biller_reference is not None:
                self.resolve(
                    payment.id,
                    paid=True,
                    biller_reference=biller_reference
                )
            else:
                # TopUpNet returned PENDING.
                # Save its biller reference while waiting for callback.
                self.payments.save(payment)
                
    def _mark_unknown(self, payment, reason):
        with self.payments.lock(payment.id):
            if payment.status is not Status.SENT_TO_BILLER:
                return  # a callback answered first
            payment.next_retry_at = datetime.now(timezone.utc) + self.retry_delays[0]
            self._step(payment, payment.time_out, reason, announce=PAYMENT_UNKNOWN)

    def recover_stranded(self) -> int:
        """After a restart, a payment still SENT_TO_BILLER has no answer.

        Treat it like a timeout: Unknown, money still held, re-queried by the
        normal retry rules. It is never refunded here.
        """
        recovered = 0
        for stranded in self.payments.sent_without_answer():
            payment = self.get(stranded.id)
            self._mark_unknown(payment, "recovered after restart")
            if payment.status is Status.UNKNOWN:
                recovered += 1
        self.publish_pending()
        return recovered

    # -- later answers ----------------------------------------------------

    def resolve(self, payment_id, paid, reason="", biller_reference=None) -> Payment:
        """Apply a biller answer: direct reply, callback, re-query or settlement."""
        with self.payments.lock(payment_id):
            payment = self.get(payment_id)
            repeated = Status.COMPLETED if paid else Status.REFUNDED
            if payment.status is repeated:
                self.audit.record(
                    "system", "DUPLICATE_ANSWER", "payment", payment.id, f"paid={paid}"
                )
                return payment
            if paid:
                self._step(payment, payment.confirm, reason)
                payment.biller_reference = biller_reference or payment.biller_reference
                self.wallet.capture(payment)
            else:
                if payment.status is not Status.FAILED:  # else finish the release
                    self._step(payment, payment.refuse, reason)
                    payment.failure_reason = reason or "refused by biller"
                self.wallet.release(payment)
                self._step(payment, payment.refund, "hold released")
            payment.next_retry_at = None
            payment.awaiting_reconciliation = False
            name = PAYMENT_COMPLETED if paid else PAYMENT_FAILED
            self.payments.save(payment, [PaymentEvent.of(name, payment)])
        self.publish_pending()
        return payment

    def run_due_retries(self, now=None) -> int:
        """Re-query Unknown payments. Call this on a timer."""
        now = now or datetime.now(timezone.utc)
        handled = 0
        for due in self.payments.due_for_retry(now):
            with self.payments.lock(due.id):
                payment = self.get(due.id)
                if payment.status is not Status.UNKNOWN or payment.next_retry_at > now:
                    continue
                self._requery(payment)
                handled += 1
        self.publish_pending()  # also sends events left by a publisher outage
        return handled

    def _requery(self, payment):
        try:
            service = self._service(payment.service_id, include_disabled=True)
            paid = self.gateway.query(service, payment)
        except Exception:
            log.warning("re-query failed for %s", payment.reference, exc_info=True)
            paid = None
        payment.retry_count += 1
        if paid is not None:
            # resolve() reads a fresh copy, so pass on the reference the
            # biller gave in its answer, or it is lost.
            self.resolve(
                payment.id,
                paid=paid,
                reason="answer to re-query",
                biller_reference=payment.biller_reference,
            )
            return
        done = payment.retry_count
        if done < len(self.retry_delays):
            gap = self.retry_delays[done] - self.retry_delays[done - 1]
            payment.next_retry_at += gap
        else:
            payment.next_retry_at = None
            payment.awaiting_reconciliation = True
            event = PaymentEvent.of(PAYMENT_UNRESOLVED, payment)
            self.payments.save(payment, [event])
            return
        self.payments.save(payment)

    # -- helpers ----------------------------------------------------------

    def _service(self, service_id, include_disabled=False):
        service = self.catalog(service_id)
        if service is None or not (service.is_active or include_disabled):
            raise UnknownService(service_id)
        return service

    def _step(self, payment, event, reason="", announce=None):
        try:
            event(reason)
        except InvalidTransition as error:
            self.audit.record(
                "system", "INVALID_TRANSITION", "payment", payment.id, str(error)
            )
            raise
        old, new, reason, _ = payment.history[-1]
        self.audit.record(
            "system", "PAYMENT_STATE", "payment", payment.id, f"{old}->{new} {reason}"
        )
        events = [PaymentEvent.of(announce, payment)] if announce else []
        self.payments.save(payment, events)

    def publish_pending(self) -> int:
        """Send the events waiting in the outbox. Called after each change and on
        the timer. A publisher failure never undoes a payment (hard case 5)."""
        try:
            return self.payments.relay_events(self.events.publish)
        except Exception:
            log.exception("could not read the outbox")
            return 0