"""The one place where modules are connected."""
import os

from app.catalog.service import CatalogService
from app.dev_stubs import AllowAll, Audit, Events, FakeBiller, FakeWallet, FixedFee
from app.payments.repository import InMemoryPayments
from app.payments.service import PaymentService
from app.payments.timeout import TimeoutGateway

database_url = os.getenv("DATABASE_URL")
audit = Audit()

if database_url:
    from app.catalog.postgres_service import PostgresCatalogService
    from app.payments.postgres_repository import PostgresPayments

    catalog = PostgresCatalogService(audit, database_url)
    payment_repository = PostgresPayments(database_url)
else:
    catalog = CatalogService(audit)
    payment_repository = InMemoryPayments()

payments = PaymentService(
    payments=payment_repository,
    catalog=catalog.payable,
    gateway=TimeoutGateway(FakeBiller(), seconds=10.0),  # Member 3
    wallet=FakeWallet(),  # Member 1
    fees=FixedFee(),  # Member 4
    fraud=AllowAll(),  # Member 1
    events=Events(),  # Member 4
    audit=audit,
)
