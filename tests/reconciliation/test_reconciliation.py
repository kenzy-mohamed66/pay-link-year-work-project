"""FR-26, US-22, US-38 and hard case #7: reconciliation with a settlement file."""
from dataclasses import replace
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from app.events import PAYMENT_COMPLETED, PAYMENT_UNKNOWN, EventBus, PaymentEvent
from app.payments.model import Status
from app.payments.ports import Service
from app.reconciliation.service import (
    MemoryReconciliation,
    ReconciliationError,
    ReconciliationService,
)
from tests.payments.conftest import World, request

TODAY = datetime.now(ZoneInfo("Africa/Cairo")).date()


class Rec:
    """Reconciliation hears payment events on a bus; it never reads the
    payments table."""

    def __init__(self, world):
        self.world, self.bus = world, EventBus()
        world.events = self.bus
        self.service = world.service()
        self.store = MemoryReconciliation()
        self.recon = ReconciliationService(
            self.store, self.service, world.catalog.get, world.audit
        )
        self.recorder = self.recon.attach(self.bus)

    def pay(self, **changes):
        return self.service.pay(request(**changes))

    def run(self, *lines, biller="ELECTROCO"):
        content = "reference,amount\n" + "".join(f"{r},{a}\n" for r, a in lines)
        return self.recon.reconcile("support-1", biller, TODAY, content)


def results(file):
    return {item.reference: item.result for item in file.items}


@pytest.fixture
def rec():
    return Rec(World())


@pytest.fixture
def slow_rec():
    world = World()
    world.timeout_seconds, world.biller.delay = 0.2, 0.5
    return Rec(world)


def exhaust_retries(rec, payment):
    start = payment.next_retry_at - timedelta(minutes=1)
    for minutes in (1, 5, 15):
        rec.service.run_due_retries(start + timedelta(minutes=minutes))
    assert payment.awaiting_reconciliation


def test_listed_completed_payment_with_the_same_amount_is_matched(rec):
    payment = rec.pay()
    assert results(rec.run((payment.reference, "350.00"))) == {payment.reference: "MATCHED"}


def test_different_amount_is_flagged_and_nothing_changes(rec):
    payment = rec.pay()
    file = rec.run((payment.reference, "300.00"))
    assert results(file) == {payment.reference: "AMOUNT_MISMATCH"}
    assert payment.status is Status.COMPLETED
    assert [i.needs_review for i in file.items] == [True]


@pytest.mark.parametrize("how", ["refused", "rejected"])
def test_hard_case_7_listed_payment_that_paylink_has_as_failed_is_flagged(rec, how):
    if how == "refused":
        rec.world.biller.refuse_with = "E42 meter closed"
    else:
        rec.world.fraud.reason = "account blocked"
    payment = rec.pay()
    status_before = payment.status
    available = rec.world.wallet.available

    file = rec.run((payment.reference, "350.00"))

    assert results(file) == {payment.reference: "STATUS_MISMATCH"}
    assert file.items[0].paylink_status == status_before.value
    assert file.items[0].needs_review  # for support to review
    assert payment.status is status_before  # not changed automatically
    assert rec.world.wallet.available == available


def test_listed_payment_paylink_does_not_have_is_missing_in_paylink(rec):
    file = rec.run(("PL-UNKNOWN", "10.00"))
    assert results(file) == {"PL-UNKNOWN": "MISSING_IN_PAYLINK"}
    assert file.items[0].needs_review


def test_unknown_payment_listed_as_paid_becomes_completed(slow_rec):
    payment = slow_rec.pay()
    assert payment.status is Status.UNKNOWN

    file = slow_rec.run((payment.reference, "350.00"))

    assert results(file) == {payment.reference: "RESOLVED_COMPLETED"}
    assert payment.status is Status.COMPLETED
    assert slow_rec.world.wallet.captured == [payment.id]
    assert slow_rec.world.wallet.holds == {}
    assert not file.items[0].needs_review


def test_unknown_payment_with_a_different_amount_is_not_resolved(slow_rec):
    payment = slow_rec.pay()
    file = slow_rec.run((payment.reference, "340.00"))
    assert results(file) == {payment.reference: "AMOUNT_MISMATCH"}
    assert payment.status is Status.UNKNOWN


def test_unknown_payment_missing_from_the_file_fails_and_is_refunded(slow_rec):
    payment = slow_rec.pay()
    exhaust_retries(slow_rec, payment)

    file = slow_rec.run()  # the biller received nothing

    assert results(file) == {payment.reference: "RESOLVED_FAILED"}
    assert payment.status is Status.REFUNDED
    assert slow_rec.world.wallet.available == Decimal("1000.00")
    assert slow_rec.world.wallet.holds == {}


def test_unknown_payment_still_being_retried_is_left_alone(slow_rec):
    payment = slow_rec.pay()
    assert not payment.awaiting_reconciliation
    assert slow_rec.run().items == []
    assert payment.status is Status.UNKNOWN


def test_completed_payment_of_the_day_missing_from_the_file_is_flagged(rec):
    payment = rec.pay()
    file = rec.run()
    assert results(file) == {payment.reference: "MISSING_IN_SETTLEMENT"}
    assert payment.status is Status.COMPLETED


def test_other_billers_payments_are_ignored(rec):
    rec.world.catalog["water"] = Service("water", "AQUACO", Decimal("5"), Decimal("10000"))
    water = rec.pay(service_id="water", idempotency_key="water-1")
    assert water.status is Status.COMPLETED
    assert rec.run().items == []  # an ElectroCo file says nothing about AquaCo
    assert results(rec.run((water.reference, "350.00"))) == {
        water.reference: "MISSING_IN_PAYLINK"
    }


def test_a_line_repeated_in_the_file_is_flagged_once_applied_once(slow_rec):
    payment = slow_rec.pay()
    line = (payment.reference, "350.00")
    file = slow_rec.run(line, line)
    assert [i.result for i in file.items] == ["RESOLVED_COMPLETED", "DUPLICATE_IN_FILE"]
    assert slow_rec.world.wallet.captured == [payment.id]


def test_uploading_the_same_file_again_changes_nothing_more(slow_rec):
    payment = slow_rec.pay()
    line = (payment.reference, "350.00")
    assert results(slow_rec.run(line)) == {payment.reference: "RESOLVED_COMPLETED"}
    assert results(slow_rec.run(line)) == {payment.reference: "MATCHED"}
    assert slow_rec.world.wallet.captured == [payment.id]


@pytest.mark.parametrize(
    "content",
    [
        "",
        "ref,total\nPL-1,5.00\n",
        "reference,amount\n,5.00\n",
        "reference,amount\nPL-1,abc\n",
        "reference,amount\nPL-1,-5\n",
        "reference,amount\nPL-1\n",
    ],
)
def test_malformed_file_is_refused_and_no_report_is_made(rec, content):
    rec.pay()
    with pytest.raises(ReconciliationError):
        rec.recon.reconcile("support-1", "ELECTROCO", TODAY, content)
    assert rec.recon.files() == []


def test_report_counts_and_review(rec):
    ok = rec.pay()
    file = rec.run((ok.reference, "350.00"), ("PL-NOPE", "9.00"))
    assert file.summary() == {"MATCHED": 1, "MISSING_IN_PAYLINK": 1}
    assert [i.reference for i in file.items if i.needs_review] == ["PL-NOPE"]

    flagged = next(i for i in file.items if i.needs_review)
    reviewed = rec.recon.review("support-1", flagged.id)
    assert reviewed.reviewed and not reviewed.needs_review
    assert rec.recon.get(file.id).items[1].reviewed
    assert rec.world.audit.records[-1][:2] == ("support-1", "RECONCILIATION_REVIEWED")


def test_unknown_file_and_item_ids(rec):
    with pytest.raises(ReconciliationError):
        rec.recon.get("nope")
    with pytest.raises(ReconciliationError):
        rec.recon.review("support-1", "nope")


def test_every_run_is_audited(rec):
    rec.run()
    action = [r for r in rec.world.audit.records if r[1] == "RECONCILIATION_RUN"]
    assert len(action) == 1 and action[0][0] == "support-1"


# -- its own copy of the payments, filled from events (ADR 3) ------------------


def test_each_payment_event_updates_reconciliations_own_copy(rec):
    payment = rec.pay()
    [record] = rec.store.records()
    assert (record.id, record.reference, record.status) == (
        payment.id, payment.reference, Status.COMPLETED,
    )


def test_a_payment_reconciliation_never_heard_about_is_missing_in_paylink(rec):
    rec.recon.detach(rec.bus, rec.recorder)
    payment = rec.pay()  # completed, but the event never reached reconciliation
    assert results(rec.run((payment.reference, "350.00"))) == {
        payment.reference: "MISSING_IN_PAYLINK"
    }


def test_an_older_event_does_not_overwrite_a_newer_one(rec):
    payment = rec.pay()
    completed = PaymentEvent.of(PAYMENT_COMPLETED, payment)
    late = replace(
        PaymentEvent.of(PAYMENT_UNKNOWN, payment),
        status="UNKNOWN", occurred_at=completed.occurred_at - timedelta(seconds=5),
    )
    rec.recorder.update(PAYMENT_UNKNOWN, late)  # delivered late by the broker
    rec.recorder.update(PAYMENT_COMPLETED, completed)  # and the same one again
    [record] = rec.store.records()
    assert record.status is Status.COMPLETED
