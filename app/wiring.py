"""The one place where modules are connected."""
from app.catalog.service import CatalogService
from app.dev_stubs import AllowAll, Audit, Events, FakeBiller, FakeWallet, FixedFee
from app.payments.repository import InMemoryPayments
from app.payments.service import PaymentService
from app.payments.timeout import TimeoutGateway

audit = Audit()
catalog = CatalogService(audit)
payments = PaymentService(
    payments=InMemoryPayments(),
    catalog=catalog.payable,
    gateway=TimeoutGateway(FakeBiller(), seconds=10.0),  # Member 3
    wallet=FakeWallet(),  # Member 1
    fees=FixedFee(),  # Member 4
    fraud=AllowAll(),  # Member 1
    events=Events(),  # Member 4
    audit=audit,
)
