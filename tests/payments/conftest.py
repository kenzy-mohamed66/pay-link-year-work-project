from decimal import Decimal

import pytest

from app.payments.ports import Service
from app.payments.repository import InMemoryPayments
from app.payments.service import PaymentService, PayRequest
from app.payments.timeout import TimeoutGateway
from tests.payments.fakes import AllowAll, Audit, Events, FakeBiller, FakeWallet, FixedFee

ELECTRICITY = Service("electricity", "ELECTROCO", Decimal("5"), Decimal("10000"))


class World:
    def __init__(self):
        self.wallet = FakeWallet()
        self.biller = FakeBiller()
        self.fraud = AllowAll()
        self.events = Events()
        self.audit = Audit()
        self.payments = InMemoryPayments()
        self.catalog = {"electricity": ELECTRICITY}
        self.timeout_seconds = 5.0

    def service(self):
        return PaymentService(
            payments=self.payments,
            catalog=self.catalog.get,
            gateway=TimeoutGateway(self.biller, self.timeout_seconds),
            wallet=self.wallet,
            fees=FixedFee(),
            fraud=self.fraud,
            events=self.events,
            audit=self.audit,
        )


def request(**changes):
    data = {
        "customer_id": "sara",
        "service_id": "electricity",
        "amount": Decimal("350.00"),
        "fields": {"meter_number": "123"},
        "idempotency_key": "key-1",
    }
    return PayRequest(**{**data, **changes})


@pytest.fixture
def world():
    return World()
