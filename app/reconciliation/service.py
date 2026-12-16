"""Reconciliation (FR-26): compare the biller's settlement file with our payments.

Reconciliation keeps its own copy of the payments (PaymentRecord), filled from
payment events, and never reads the payments table (ADR 3). Only Payments may
change a payment, so an Unknown payment is resolved through PaymentService.
"""
import csv
import io
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from uuid import uuid4
from zoneinfo import ZoneInfo

from app.events import PAYMENT_EVENTS
from app.payments.model import Status

CAIRO = ZoneInfo("Africa/Cairo")

# Differences that support must look at. The other results need no action.
FLAGGED = {
    "AMOUNT_MISMATCH",
    "STATUS_MISMATCH",
    "MISSING_IN_PAYLINK",
    "MISSING_IN_SETTLEMENT",
    "DUPLICATE_IN_FILE",
}
RESULTS = FLAGGED | {"MATCHED", "RESOLVED_COMPLETED", "RESOLVED_FAILED"}


class ReconciliationError(Exception):
    pass


@dataclass
class Item:
    reference: str
    biller_amount: Decimal | None
    payment_id: str | None
    paylink_status: str | None
    result: str
    note: str = ""
    reviewed: bool = False
    id: str = field(default_factory=lambda: str(uuid4()))

    @property
    def needs_review(self):
        return self.result in FLAGGED and not self.reviewed


@dataclass
class SettlementFile:
    biller_code: str
    file_date: date
    uploaded_by: str
    items: list = field(default_factory=list)
    uploaded_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    id: str = field(default_factory=lambda: str(uuid4()))

    def summary(self):
        return dict(Counter(item.result for item in self.items))

    def needs_review(self):
        return sum(1 for item in self.items if item.needs_review)


def parse_settlement(content: str):
    """The (reference, amount) lines of a CSV file, or ReconciliationError."""
    reader = csv.DictReader(io.StringIO(content.lstrip("﻿")))
    names = [name.strip() for name in reader.fieldnames or []]
    if names != ["reference", "amount"]:
        raise ReconciliationError("the file must have the columns: reference,amount")
    reader.fieldnames = names
    lines = []
    for number, row in enumerate(reader, start=2):
        reference = (row["reference"] or "").strip()
        try:
            amount = Decimal((row["amount"] or "").strip())
            valid = amount.is_finite() and amount > 0
        except InvalidOperation:
            valid = False
        if not reference or not valid:
            raise ReconciliationError(f"line {number} is not a valid payment line")
        lines.append((reference, amount))
    return lines


@dataclass
class PaymentRecord:
    """Reconciliation's copy of a payment, as the last event described it."""

    id: str
    reference: str
    service_id: str
    amount: Decimal
    status: Status
    awaiting_reconciliation: bool
    created_at: datetime
    updated_at: datetime  # occurred_at of the event: an older one never wins

    @classmethod
    def of(cls, event):
        return cls(
            event.payment_id, event.reference, event.service_id, event.amount,
            Status(event.status), event.awaiting_reconciliation, event.created_at,
            event.occurred_at,
        )


class PaymentRecorder:
    """Concrete observer: copies every payment event into reconciliation's data."""

    def __init__(self, service):
        self.service = service

    def update(self, name, event):
        self.service.record(event)

    def __repr__(self):
        return "PaymentRecorder()"


class MemoryReconciliation:
    def __init__(self):
        self._files = {}
        self._records = {}

    def save_record(self, event):
        record = PaymentRecord.of(event)
        current = self._records.get(record.id)
        if current is None or current.updated_at <= record.updated_at:
            self._records[record.id] = record

    def records(self):
        return list(self._records.values())

    def add_file(self, file):
        self._files[file.id] = file

    def get_file(self, file_id):
        return self._files.get(file_id)

    def files(self):
        return list(reversed(self._files.values()))

    def item(self, item_id):
        for file in self._files.values():
            for item in file.items:
                if item.id == item_id:
                    return item
        return None

    def save_item(self, item):
        pass  # the object is already the stored one


class ReconciliationService:
    """payments is the PaymentService (it applies late biller answers),
    biller_of(service_id) gives the catalog entry that holds the biller code."""

    def __init__(self, store, payments, biller_of, audit):
        self.store, self.payments, self.audit = store, payments, audit
        self.biller_of = biller_of

    def attach(self, bus):
        """Subscribe the recorder to every payment event. Returns it, for detach()."""
        recorder = PaymentRecorder(self)
        for name in PAYMENT_EVENTS:
            bus.subscribe(name, recorder)
        return recorder

    def detach(self, bus, recorder):
        for name in PAYMENT_EVENTS:
            bus.unsubscribe(name, recorder)

    def record(self, event):
        """Keep the newest state of the payment; a repeated event changes nothing."""
        self.store.save_record(event)

    def reconcile(self, actor, biller_code, file_date: date, content) -> SettlementFile:
        code = biller_code.strip().upper()
        lines = parse_settlement(content)  # a bad file stops here: no report at all
        ours = {p.reference: p for p in self.store.records() if self._biller(p) == code}
        file = SettlementFile(code, file_date, actor)

        listed = set()
        for reference, amount in lines:
            if reference in listed:
                file.items.append(
                    Item(reference, amount, None, None, "DUPLICATE_IN_FILE")
                )
                continue
            listed.add(reference)
            file.items.append(self._listed(ours.get(reference), reference, amount))

        for reference, payment in ours.items():
            if reference not in listed:
                item = self._not_listed(payment, file_date)
                if item:
                    file.items.append(item)

        self.store.add_file(file)
        self.audit.record(
            actor, "RECONCILIATION_RUN", "settlement_file", file.id,
            f"{code} {file_date} {file.summary()}",
        )
        return file

    def get(self, file_id) -> SettlementFile:
        file = self.store.get_file(file_id)
        if file is None:
            raise ReconciliationError("report not found")
        return file

    def files(self):
        return self.store.files()

    def review(self, actor, item_id) -> Item:
        item = self.store.item(item_id)
        if item is None:
            raise ReconciliationError("item not found")
        item.reviewed = True
        self.store.save_item(item)
        self.audit.record(
            actor, "RECONCILIATION_REVIEWED", "reconciliation_item", item.id, item.result
        )
        return item

    # -- the rules -----------------------------------------------------------

    def _listed(self, payment, reference, amount):
        """The biller says it received this payment."""
        if payment is None:
            return Item(reference, amount, None, None, "MISSING_IN_PAYLINK")
        item = Item(reference, amount, payment.id, payment.status.value, "")
        if payment.amount != amount:
            item.result = "AMOUNT_MISMATCH"
            item.note = f"PayLink has {payment.amount}"
        elif payment.status is Status.COMPLETED:
            item.result = "MATCHED"
        elif payment.status is Status.UNKNOWN:
            item.result = self._resolve(payment, paid=True, item=item)
        else:  # hard case 7: flag it, never change the payment on our own
            item.result = "STATUS_MISMATCH"
            item.note = f"the biller received it, PayLink has {payment.status.value}"
        return item

    def _not_listed(self, payment, file_date):
        """The biller did not list this payment."""
        item = Item(payment.reference, None, payment.id, payment.status.value, "")
        if (
            payment.status is Status.UNKNOWN
            and payment.awaiting_reconciliation
            and self._day(payment) <= file_date
        ):
            item.result = self._resolve(payment, paid=False, item=item)
            return item
        if payment.status is Status.COMPLETED and self._day(payment) == file_date:
            item.result = "MISSING_IN_SETTLEMENT"
            return item
        return None

    def _resolve(self, payment, paid, item):
        try:
            self.payments.resolve(
                payment.id, paid=paid, reason="settlement file reconciliation"
            )
        except Exception as error:  # e.g. a callback answered a moment earlier
            item.note = f"could not apply the answer: {type(error).__name__}"
            return "STATUS_MISMATCH"
        return "RESOLVED_COMPLETED" if paid else "RESOLVED_FAILED"

    def _biller(self, payment):
        service = self.biller_of(payment.service_id)
        return service.biller_code.upper() if service else None

    @staticmethod
    def _day(payment):
        return payment.created_at.astimezone(CAIRO).date()
