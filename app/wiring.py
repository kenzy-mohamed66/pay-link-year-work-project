"""The one place where modules are connected."""
import os

from app.accounts.service import AccountError, AccountService
from app.catalog.service import CatalogService
from app.dev_stubs import Audit
from app.events import EventBus
from app.notifications.providers import SimulatedProvider
from app.notifications.service import MemoryNotifications, NotificationService
from app.integrations.adapter import BillerGatewayAdapter
from app.config import LiveRules, MemorySettings, load_rules
from app.fees.service import FeeService, MemoryFees
from app.fraud.rules import FraudChain
from app.payments.repository import InMemoryPayments
from app.payments.service import PaymentService
from app.payments.timeout import TimeoutGateway
from app.reconciliation.service import MemoryReconciliation, ReconciliationService
from app.wallet.service import WalletService

database_url = os.getenv("DATABASE_URL")
if database_url:
    from app.catalog.postgres_service import PostgresCatalogService
    from app.fees.postgres import PostgresFees
    from app.notifications.postgres import PostgresNotifications
    from app.reconciliation.postgres import PostgresReconciliation
    from app.payments.postgres_repository import PostgresPayments

    from app.accounts.postgres import PostgresAccounts, PostgresAudit
    from app.settings_postgres import PostgresSettings
    from app.wallet.postgres import PostgresWallet

    audit = PostgresAudit(database_url)
    accounts = PostgresAccounts(audit, database_url)
    wallet = PostgresWallet(database_url)
    catalog = PostgresCatalogService(audit, database_url)
    payment_repository = PostgresPayments(database_url)
    settings = PostgresSettings(database_url)
    fee_store = PostgresFees(database_url)
    notification_store = PostgresNotifications(database_url)
    reconciliation_store = PostgresReconciliation(database_url)
else:
    audit = Audit()
    accounts = AccountService(audit)
    wallet = WalletService()
    catalog = CatalogService(audit)
    payment_repository = InMemoryPayments()
    settings = MemorySettings()
    fee_store = MemoryFees()
    notification_store = MemoryNotifications()
    reconciliation_store = MemoryReconciliation()


def payments_of(customer_id):
    return [p for p in payment_repository.all() if p.customer_id == customer_id]


rules = LiveRules(load_rules(), settings)
wallet.rules, wallet.audit = rules, audit
fees = FeeService(fee_store)

# Observer pattern: Notifications listens to payment events.
# SMS_PROVIDER_DOWN=1 makes the simulated SMS provider fail (hard case 5 demo).
notifications = NotificationService(
    notification_store,
    {
        "SMS": SimulatedProvider("SMS", down=os.getenv("SMS_PROVIDER_DOWN") == "1"),
        "PUSH": SimulatedProvider("PUSH"),
    },
    audit,
)
events = EventBus()
events.subscribe("payment.completed", notifications.on_payment_event)
events.subscribe("payment.failed", notifications.on_payment_event)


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
    gateway=TimeoutGateway(BillerGatewayAdapter(), seconds=10.0),  # Member 3
    wallet=wallet,
    fees=fees,
    fraud=FraudChain(accounts, payments_of, rules),
    events=events,
    audit=audit,
)

# Reconciliation: compares a biller's settlement file with our payments (FR-26).
reconciliation = ReconciliationService(
    reconciliation_store,
    payments,
    payment_repository.all,
    catalog.payable,
    audit,
)
