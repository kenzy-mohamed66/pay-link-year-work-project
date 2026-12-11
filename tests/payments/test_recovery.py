"""Crash recovery: payments stranded in SENT_TO_BILLER after a restart."""
from datetime import timedelta
from decimal import Decimal

from app.payments.model import Status
from tests.payments.conftest import request


def stranded(world):
    """A payment whose biller call never got an answer (like a crash mid-call)."""
    world.biller.pay = lambda service, payment: None
    service = world.service()
    return service, service.pay(request())


def test_stranded_payment_becomes_unknown_and_money_stays_held(world):
    service, payment = stranded(world)
    assert payment.status is Status.SENT_TO_BILLER

    assert service.recover_stranded() == 1

    assert payment.status is Status.UNKNOWN
    assert world.wallet.holds == {payment.id: Decimal("352.50")}
    assert world.wallet.available == Decimal("647.50")
    action, details = world.audit.records[-1][1], world.audit.records[-1][4]
    assert action == "PAYMENT_STATE" and "recovered after restart" in details


def test_recovered_payment_enters_the_retry_process(world):
    service, payment = stranded(world)
    service.recover_stranded()
    start = payment.next_retry_at - timedelta(minutes=1)
    world.biller.requery_answer = True

    assert service.run_due_retries(start) == 0
    assert service.run_due_retries(start + timedelta(minutes=1)) == 1
    assert payment.status is Status.COMPLETED


def test_recovery_leaves_other_payments_alone(world):
    service = world.service()
    done = service.pay(request(idempotency_key="a"))
    world.fraud.reason = "blocked account"
    rejected = service.pay(request(idempotency_key="b"))

    assert service.recover_stranded() == 0
    assert done.status is Status.COMPLETED
    assert rejected.status is Status.REJECTED


def test_recovery_runs_once(world):
    service, payment = stranded(world)
    assert service.recover_stranded() == 1
    assert service.recover_stranded() == 0
    assert payment.status is Status.UNKNOWN