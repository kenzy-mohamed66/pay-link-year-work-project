"""The outbox in PostgreSQL: the event is stored in the payment's transaction."""
import os
from decimal import Decimal
from random import randrange

import pytest

DSN = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DSN, reason="needs a PostgreSQL database")

import psycopg  # noqa: E402

from app.accounts.postgres import PostgresAccounts, PostgresAudit  # noqa: E402
from app.catalog.postgres_service import PostgresCatalogService  # noqa: E402
from app.dev_stubs import AllowAll, Events, FakeBiller, FixedFee  # noqa: E402
from app.payments.postgres_repository import PostgresPayments  # noqa: E402
from app.payments.service import PaymentService, PayRequest  # noqa: E402
from app.wallet.postgres import PostgresWallet  # noqa: E402


def stored_events(payment_id):
    with psycopg.connect(DSN) as conn:
        return conn.execute(
            "SELECT name, sent_at IS NOT NULL FROM outbox_event"
            " WHERE payload->>'payment_id' = %s ORDER BY seq",
            (payment_id,),
        ).fetchall()


def test_broker_down_the_event_waits_in_the_database_and_is_sent_later():
    audit = PostgresAudit(DSN)
    user = PostgresAccounts(audit, DSN).register("Db Outbox", f"010{randrange(10**8):08d}")
    catalog = PostgresCatalogService(audit, DSN)
    biller = catalog.add_biller("t", f"O{randrange(10**8)}", "Test", "REST")
    service = catalog.add_service(
        "t", biller.id, "Bill", Decimal("5"), Decimal("10000"), ["meter"]
    )
    wallet = PostgresWallet(DSN)
    wallet.top_up(user.id, Decimal("1000.00"))
    events = Events()
    events.broken = True  # the broker is down
    payments = PaymentService(
        PostgresPayments(DSN), catalog.payable, FakeBiller(), wallet,
        FixedFee(), AllowAll(), events, audit,
    )

    payment = payments.pay(PayRequest(user.id, service.id, Decimal("350.00"), f"k-{user.id}"))

    assert payment.status.value == "COMPLETED"
    assert stored_events(payment.id) == [("payment.completed", False)]

    events.broken = False
    restarted = PaymentService(  # as after a restart: nothing kept in memory
        PostgresPayments(DSN), catalog.payable, FakeBiller(), wallet,
        FixedFee(), AllowAll(), events, audit,
    )
    restarted.publish_pending()
    assert stored_events(payment.id) == [("payment.completed", True)]
    assert [e.payment_id for e in events.sent if e.payment_id == payment.id] == [payment.id]
