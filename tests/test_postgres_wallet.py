import os
from decimal import Decimal
from random import randrange

import pytest

DSN = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DSN, reason="needs a PostgreSQL database")

from app.accounts.postgres import PostgresAccounts, PostgresAudit  # noqa: E402
from app.catalog.postgres_service import PostgresCatalogService  # noqa: E402
from app.config import LiveRules, Rules  # noqa: E402
from app.dev_stubs import AllowAll, Events, FakeBiller, FixedFee  # noqa: E402
from app.payments.postgres_repository import PostgresPayments  # noqa: E402
from app.payments.service import PaymentService, PayRequest  # noqa: E402
from app.settings_postgres import PostgresSettings  # noqa: E402
from app.wallet.postgres import PostgresWallet  # noqa: E402


def test_payment_moves_money_and_it_survives_a_restart():
    audit = PostgresAudit(DSN)
    accounts = PostgresAccounts(audit, DSN)
    user = accounts.register("Db Test", f"010{randrange(10**8):08d}")
    catalog = PostgresCatalogService(audit, DSN)
    biller = catalog.add_biller("t", f"W{randrange(10**8)}", "Test", "REST")
    service = catalog.add_service(
        "t", biller.id, "Bill", Decimal("5"), Decimal("10000"), ["meter"]
    )
    wallet = PostgresWallet(DSN)
    wallet.top_up(user.id, Decimal("1000.00"))
    payments = PaymentService(
        PostgresPayments(DSN), catalog.payable, FakeBiller(), wallet,
        FixedFee(), AllowAll(), Events(), audit,
    )

    request = PayRequest(user.id, service.id, Decimal("350.00"), f"k-{user.id}")
    assert payments.pay(request).status.value == "COMPLETED"

    restarted = PostgresWallet(DSN)
    assert restarted.available(user.id) == Decimal("647.50")
    assert restarted.held(user.id) == Decimal("0.00")


def test_login_and_changed_rules_are_stored():
    accounts = PostgresAccounts(PostgresAudit(DSN), DSN)
    phone = f"011{randrange(10**8):08d}"
    user = accounts.register("Db Login", phone)
    accounts.set_password(user.id, "secret-pass-1")
    assert accounts.authenticate(phone, "secret-pass-1").id == user.id
    assert accounts.authenticate(phone, "wrong") is None

    rules = LiveRules(Rules(), PostgresSettings(DSN))
    rules.change(user.id, "velocity_max", "5")
    assert LiveRules(Rules(velocity_max=9), PostgresSettings(DSN)).velocity_max == 5
