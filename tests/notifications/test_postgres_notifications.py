import os
from decimal import Decimal
from random import randrange

import pytest

DSN = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DSN, reason="needs a PostgreSQL database")

from app.accounts.postgres import PostgresAccounts, PostgresAudit  # noqa: E402
from app.catalog.postgres_service import PostgresCatalogService  # noqa: E402
from app.dev_stubs import AllowAll, FakeBiller, FixedFee  # noqa: E402
from app.events import PAYMENT_COMPLETED, EventBus, PaymentEvent  # noqa: E402
from app.notifications.postgres import PostgresNotifications  # noqa: E402
from app.notifications.service import NotificationService  # noqa: E402
from app.payments.postgres_repository import PostgresPayments  # noqa: E402
from app.payments.service import PaymentService, PayRequest  # noqa: E402
from app.wallet.postgres import PostgresWallet  # noqa: E402


class Provider:
    def __init__(self, down=False):
        self.down = down

    def send(self, user_id, message):
        if self.down:
            raise ConnectionError("down")


def test_notifications_are_stored_and_the_retry_survives_a_restart():
    audit = PostgresAudit(DSN)
    user = PostgresAccounts(audit, DSN).register("Db Notify", f"010{randrange(10**8):08d}")
    catalog = PostgresCatalogService(audit, DSN)
    biller = catalog.add_biller("t", f"N{randrange(10**8)}", "Test", "REST")
    service = catalog.add_service(
        "t", biller.id, "Bill", Decimal("5"), Decimal("10000"), ["meter"]
    )
    wallet = PostgresWallet(DSN)
    wallet.top_up(user.id, Decimal("1000.00"))
    notes = NotificationService(
        PostgresNotifications(DSN), {"SMS": Provider(down=True), "PUSH": Provider()}, audit
    )
    bus = EventBus()
    notes.attach(bus)
    payments = PaymentService(
        PostgresPayments(DSN), catalog.payable, FakeBiller(), wallet,
        FixedFee(), AllowAll(), bus, audit,
    )

    payment = payments.pay(PayRequest(user.id, service.id, Decimal("350.00"), f"k-{user.id}"))
    assert payment.status.value == "COMPLETED"
    # The broker may deliver the event again: no second notification is stored.
    bus.publish(PAYMENT_COMPLETED, PaymentEvent.of(PAYMENT_COMPLETED, payment))
    assert len(notes.for_payment(payment.id)) == 2

    restarted = NotificationService(
        PostgresNotifications(DSN), {"SMS": Provider(), "PUSH": Provider()}, audit
    )
    found = {n.channel: n for n in restarted.for_payment(payment.id)}
    assert (found["PUSH"].status, found["SMS"].status) == ("SENT", "PENDING")
    assert restarted.run_due(found["SMS"].next_attempt_at) == 1
    assert restarted.for_user(user.id)[0].status == "SENT" or all(
        n.status == "SENT" for n in restarted.for_user(user.id)
    )

