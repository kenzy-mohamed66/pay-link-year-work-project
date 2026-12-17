"""Re-query of the mock billers (FR-13, US-21), through the real adapter."""
import copy
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.integrations.adapter import BillerGatewayAdapter
from app.integrations.aquaco import AquaCoIntegration
from app.integrations.electroco import ElectroCoIntegration
from app.integrations.topupnet import TopUpNetIntegration
from app.payments.model import Status
from app.payments.ports import BillerRefused, Service
from app.payments.repository import InMemoryPayments
from tests.payments.conftest import World, request

ELECTROCO = Service("electricity", "ELECTROCO", Decimal("5"), Decimal("10000"))
AQUACO = Service("water", "AQUACO", Decimal("5"), Decimal("10000"))
TOPUPNET = Service("mobile", "TOPUPNET", Decimal("5"), Decimal("10000"))
NEWCO = Service("new", "NEWCO", Decimal("5"), Decimal("10000"))


@dataclass
class Sent:
    """The parts of a Payment the adapter reads and writes."""

    amount: Decimal = Decimal("100.00")
    fields: dict = field(default_factory=lambda: {"customer_number": "12345"})
    reference: str = field(default_factory=lambda: f"PL-{uuid4().hex[:16].upper()}")
    biller_reference: str | None = None


class CopyingPayments(InMemoryPayments):
    """Like PostgreSQL: every read returns a fresh copy, so only what is saved stays."""

    def get(self, payment_id):
        return copy.deepcopy(super().get(payment_id))


@pytest.fixture
def adapter():
    return BillerGatewayAdapter()


@pytest.mark.parametrize("service", [ELECTROCO, AQUACO])
def test_query_says_paid_for_a_payment_the_biller_took(adapter, service):
    payment = Sent()
    reference = adapter.pay(service, payment)
    assert adapter.query(service, payment) is True
    assert reference.startswith(("ECO-V2-", "AQUA-"))


@pytest.mark.parametrize("service", [ELECTROCO, AQUACO, TOPUPNET])
def test_query_has_no_answer_for_a_payment_the_biller_never_saw(adapter, service):
    # Never "not paid" on a guess: it may still be on its way (US-22).
    assert adapter.query(service, Sent()) is None


def test_query_follows_topupnet_from_pending_to_the_callback(adapter):
    paid, refused = Sent(), Sent()
    assert adapter.pay(TOPUPNET, paid) is None  # accepted, answer comes later
    adapter.pay(TOPUPNET, refused)
    assert adapter.query(TOPUPNET, paid) is None

    topupnet = TopUpNetIntegration()
    topupnet.handle_callback({"biller_reference": paid.biller_reference, "status": "SUCCESS"})
    topupnet.handle_callback({"biller_reference": refused.biller_reference, "status": "FAILED"})
    assert adapter.query(TOPUPNET, paid) is True
    assert adapter.query(TOPUPNET, refused) is False


def test_query_of_a_biller_without_integration_has_no_answer(adapter):
    payment = Sent()
    assert adapter.pay(NEWCO, payment).startswith("NEWCO-")
    assert adapter.query(NEWCO, payment) is None


def test_every_payment_gets_its_own_biller_reference():
    # Reconciliation tells payments apart by reference.
    for integration in (ElectroCoIntegration(), AquaCoIntegration()):
        first, second = (
            integration.pay("BILL", Decimal("10"), {"customer_number": "1"})["biller_reference"]
            for _ in range(2)
        )
        assert first != second


def test_inquiry_without_customer_data_is_refused(adapter):
    with pytest.raises(BillerRefused):
        adapter.inquire(ELECTROCO, {})


def test_slow_biller_payment_becomes_unknown_then_completed_by_requery(monkeypatch):
    """US-20 then US-21: the answer is lost to the timeout, the re-query finds it."""
    monkeypatch.setenv("ELECTROCO_DELAY_SECONDS", "0.3")
    world = World()
    world.biller, world.timeout_seconds = BillerGatewayAdapter(), 0.1
    world.payments = CopyingPayments()
    service = world.service()

    payment = service.pay(request())
    assert payment.status is Status.UNKNOWN
    assert world.wallet.holds == {payment.id: Decimal("352.50")}

    time.sleep(0.5)  # the slow biller finishes and records the payment
    later = datetime.now(timezone.utc) + timedelta(minutes=2)
    assert service.run_due_retries(now=later) == 1

    done = service.get(payment.id)
    assert done.status is Status.COMPLETED
    assert world.wallet.holds == {}
    # The re-query also learns the biller's reference, needed to match the
    # payment with ElectroCo's records.
    assert done.biller_reference.startswith("ECO-V2-")


def test_bill_inquiry_refusal_is_a_400_not_a_server_error():
    from app.main import app
    from tests.helpers import staff_headers

    client = TestClient(app)
    admin = staff_headers(client, "ADMIN")
    biller = client.post(
        "/admin/billers",
        json={"code": f"Q{uuid4().hex[:8]}", "name": "Q", "protocol": "REST"},
        headers=admin,
    ).json()
    service = client.post(
        f"/admin/billers/{biller['id']}/services",
        json={"name": "Bill", "min_amount": "5", "max_amount": "100",
              "input_fields": ["meter_number"]},
        headers=admin,
    ).json()
    response = client.post("/bills/inquiry", json={"service_id": service["id"], "fields": {}})
    assert response.status_code == 400
    assert response.json()["detail"] == "Customer information is required"
