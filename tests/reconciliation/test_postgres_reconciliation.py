import os
from datetime import datetime
from decimal import Decimal
from random import randrange
from zoneinfo import ZoneInfo

import pytest

DSN = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DSN, reason="needs a PostgreSQL database")

from app.accounts.postgres import PostgresAccounts, PostgresAudit  # noqa: E402
from app.catalog.postgres_service import PostgresCatalogService  # noqa: E402
from app.dev_stubs import AllowAll, FakeBiller, FixedFee  # noqa: E402
from app.events import EventBus  # noqa: E402
from app.payments.postgres_repository import PostgresPayments  # noqa: E402
from app.payments.service import PaymentService, PayRequest  # noqa: E402
from app.reconciliation.postgres import PostgresReconciliation  # noqa: E402
from app.reconciliation.service import ReconciliationService  # noqa: E402
from app.wallet.postgres import PostgresWallet  # noqa: E402

TODAY = datetime.now(ZoneInfo("Africa/Cairo")).date()


def test_report_is_stored_and_review_survives_a_restart():
    audit = PostgresAudit(DSN)
    user = PostgresAccounts(audit, DSN).register("Db Recon", f"010{randrange(10**8):08d}")
    catalog = PostgresCatalogService(audit, DSN)
    code = f"R{randrange(10**8)}"
    biller = catalog.add_biller("t", code, "Test", "REST")
    service = catalog.add_service(
        "t", biller.id, "Bill", Decimal("5"), Decimal("10000"), ["meter"]
    )
    wallet = PostgresWallet(DSN)
    wallet.top_up(user.id, Decimal("1000.00"))
    bus = EventBus()
    payments = PaymentService(
        PostgresPayments(DSN), catalog.payable, FakeBiller(), wallet,
        FixedFee(), AllowAll(), bus, audit,
    )

    def reconciler():
        return ReconciliationService(
            PostgresReconciliation(DSN), payments, catalog.payable, audit
        )

    reconciler().attach(bus)  # fills reconciliation's own copy from events
    payment = payments.pay(PayRequest(user.id, service.id, Decimal("350.00"), f"k-{user.id}"))

    content = f"reference,amount\n{payment.reference},350.00\nPL-NOPE,9.00\n"
    file = reconciler().reconcile("support-1", code, TODAY, content)
    assert file.summary() == {"MATCHED": 1, "MISSING_IN_PAYLINK": 1}

    fresh = reconciler()  # a new service, as after a restart
    stored = fresh.get(file.id)
    assert [i.result for i in stored.items] == ["MATCHED", "MISSING_IN_PAYLINK"]
    assert stored.items[0].payment_id == payment.id
    flagged = stored.items[1]
    fresh.review("support-1", flagged.id)
    assert reconciler().get(file.id).items[1].reviewed
    assert file.id in [f.id for f in fresh.files()]


def test_own_copy_keeps_the_newest_state_of_a_payment():
    from dataclasses import replace
    from datetime import timedelta
    from uuid import uuid4

    from app.events import PAYMENT_COMPLETED, PAYMENT_UNKNOWN, PaymentEvent
    from app.payments.model import Payment, Status

    store = PostgresReconciliation(DSN)
    payment = Payment(customer_id=str(uuid4()), service_id=str(uuid4()),
                      amount=Decimal("20.00"), status=Status.COMPLETED)
    completed = PaymentEvent.of(PAYMENT_COMPLETED, payment)
    older = replace(PaymentEvent.of(PAYMENT_UNKNOWN, payment), status="UNKNOWN",
                    occurred_at=completed.occurred_at - timedelta(seconds=5))
    store.save_record(completed)
    store.save_record(older)  # arrives late: ignored
    store.save_record(completed)  # delivered twice: no change
    [record] = [r for r in store.records() if r.id == payment.id]
    assert (record.status, record.amount) == (Status.COMPLETED, Decimal("20.00"))
