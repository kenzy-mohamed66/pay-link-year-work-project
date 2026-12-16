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
from app.dev_stubs import AllowAll, Events, FakeBiller, FixedFee  # noqa: E402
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
    repository = PostgresPayments(DSN)
    payments = PaymentService(
        repository, catalog.payable, FakeBiller(), wallet,
        FixedFee(), AllowAll(), Events(), audit,
    )
    payment = payments.pay(PayRequest(user.id, service.id, Decimal("350.00"), f"k-{user.id}"))

    def reconciler():
        return ReconciliationService(
            PostgresReconciliation(DSN), payments, repository.all, catalog.payable, audit
        )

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
