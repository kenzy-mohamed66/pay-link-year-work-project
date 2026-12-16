"""The one place where modules are connected."""
import os

from app.accounts.service import AccountError, AccountService
from app.catalog.service import CatalogService
from app.dev_stubs import Audit, Events, FakeBiller, FixedFee
from app.config import LiveRules, MemorySettings, load_rules
from app.fraud.rules import FraudChain
from app.payments.repository import InMemoryPayments
from app.payments.service import PaymentService
from app.payments.timeout import TimeoutGateway
from app.refunds.service import MemoryRefunds, RefundService
from app.wallet.service import WalletService

database_url = os.getenv("DATABASE_URL")
if database_url:
    from app.catalog.postgres_service import PostgresCatalogService
    from app.payments.postgres_repository import PostgresPayments

    from app.accounts.postgres import PostgresAccounts, PostgresAudit
    from app.refunds.postgres import PostgresRefunds
    from app.settings_postgres import PostgresSettings
    from app.wallet.postgres import PostgresWallet

    audit = PostgresAudit(database_url)
    accounts = PostgresAccounts(audit, database_url)
    wallet = PostgresWallet(database_url)
    catalog = PostgresCatalogService(audit, database_url)
    payment_repository = PostgresPayments(database_url)
    settings = PostgresSettings(database_url)
    refund_store = PostgresRefunds(database_url)
else:
    audit = Audit()
    accounts = AccountService(audit)
    wallet = WalletService()
    catalog = CatalogService(audit)
    payment_repository = InMemoryPayments()
    settings = MemorySettings()
    refund_store = MemoryRefunds()


def payments_of(customer_id):
    return [p for p in payment_repository.all() if p.customer_id == customer_id]


rules = LiveRules(load_rules(), settings)
wallet.rules, wallet.audit = rules, audit


def create_first_admin():
    """Uses ADMIN_PHONE and ADMIN_PASSWORD, so no password is in the code."""
    phone, password = os.getenv("ADMIN_PHONE"), os.getenv("ADMIN_PASSWORD")
    if not (phone and password):
        return
    try:
        user = accounts.register("First Admin", phone, role="ADMIN")
    except AccountError:
        return  # already created
    accounts.set_password(user.id, password)


create_first_admin()

payments = PaymentService(
    payments=payment_repository,
    catalog=catalog.payable,
    gateway=TimeoutGateway(FakeBiller(), seconds=10.0),  # Member 3
    wallet=wallet,
    fees=FixedFee(),  # Member 4
    fraud=FraudChain(accounts, payments_of, rules),
    events=Events(),  # Member 4
    audit=audit,
)

refunds = RefundService(payments, wallet, audit, refund_store)
