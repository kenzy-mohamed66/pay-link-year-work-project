import os
from decimal import Decimal
from random import randrange

import pytest

DSN = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DSN, reason="needs a PostgreSQL database")

from app.accounts.postgres import PostgresAccounts, PostgresAudit  # noqa: E402
from app.catalog.postgres_service import PostgresCatalogService  # noqa: E402
from app.dev_stubs import AllowAll, Events, FakeBiller, FixedFee  # noqa: E402
from app.payments.postgres_repository import PostgresPayments  # noqa: E402
from app.payments.service import PaymentService, PayRequest  # noqa: E402
from app.refunds.postgres import PostgresRefunds  # noqa: E402
from app.refunds.service import DuplicateRefund, RefundConflict, RefundService  # noqa: E402
from app.wallet.postgres import PostgresWallet  # noqa: E402


def test_refund_is_saved_approved_once_and_credits_the_wallet():
    audit = PostgresAudit(DSN)
    user = PostgresAccounts(audit, DSN).register("Refund Db", f"010{randrange(10**8):08d}")
    catalog = PostgresCatalogService(audit, DSN)
    biller = catalog.add_biller("t", f"R{randrange(10**8)}", "Test", "REST")
    service = catalog.add_service(
        "t", biller.id, "Bill", Decimal("5"), Decimal("10000"), ["meter"]
    )
    wallet = PostgresWallet(DSN)
    wallet.top_up(user.id, Decimal("1000.00"))
    payments = PaymentService(
        PostgresPayments(DSN), catalog.payable, FakeBiller(), wallet,
        FixedFee(), AllowAll(), Events(), audit,
    )
    paid = payments.pay(PayRequest(user.id, service.id, Decimal("350.00"), f"r-{user.id}"))
    assert wallet.available(user.id) == Decimal("647.50")

    refunds = RefundService(payments, wallet, audit, PostgresRefunds(DSN))
    item = refunds.request(user.id, paid.id, "wrong meter")
    with pytest.raises(DuplicateRefund):
        refunds.request(user.id, paid.id, "again")
    refunds.approve("support-1", item.id)
    with pytest.raises(RefundConflict):
        refunds.approve("support-1", item.id)

    assert PostgresWallet(DSN).available(user.id) == Decimal("1000.00")
    assert refunds.mine(user.id)[0].status == "APPROVED"
    assert [r.id for r in refunds.waiting("PENDING") if r.customer_id == user.id] == []
