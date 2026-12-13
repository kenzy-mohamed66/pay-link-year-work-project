"""The one place where modules are connected."""
import os

from app.accounts.service import AccountService
from app.catalog.service import CatalogService
from app.dev_stubs import Audit, Events, FakeBiller, FixedFee
from app.config import load_rules
from app.fraud.rules import FraudChain
from app.payments.repository import InMemoryPayments
from app.payments.service import PaymentService
from app.payments.timeout import TimeoutGateway
from app.wallet.service import WalletService

database_url = os.getenv("DATABASE_URL")
if database_url:
    from app.catalog.postgres_service import PostgresCatalogService
    from app.payments.postgres_repository import PostgresPayments

    from app.accounts.postgres import PostgresAccounts, PostgresAudit
    from app.wallet.postgres import PostgresWallet

    audit = PostgresAudit(database_url)
    accounts = PostgresAccounts(audit, database_url)
    wallet = PostgresWallet(database_url)
    catalog = PostgresCatalogService(audit, database_url)
    payment_repository = PostgresPayments(database_url)
else:
    audit = Audit()
    accounts = AccountService(audit)
    wallet = WalletService()
    catalog = CatalogService(audit)
    payment_repository = InMemoryPayments()


def payments_of(customer_id):
    return [p for p in payment_repository.all() if p.customer_id == customer_id]


rules = load_rules()
wallet.commission_rate = rules.commission_rate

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
