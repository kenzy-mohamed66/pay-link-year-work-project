"""NetCo, the batch biller (FR-15 optional, US-8), and hard case #8.

Hard case #8: a new biller touches only the Biller Integration module. NetCo was
added with app/integrations/netco.py and one line in factory.py; the last test
runs it through the whole app with nothing but catalog configuration.
"""
import csv
import io
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.integrations.adapter import BillerGatewayAdapter
from app.integrations.factory import BillerIntegrationFactory
from app.integrations.netco import NetCoIntegration
from app.payments.ports import BillerRefused, Service

NETCO = Service("internet", "NETCO", Decimal("5"), Decimal("10000"))


@pytest.fixture(autouse=True)
def empty_batch():
    NetCoIntegration.forget_all()
    yield
    NetCoIntegration.forget_all()


def lines(content):
    return list(csv.DictReader(io.StringIO(content)))


def test_factory_returns_netco():
    assert isinstance(BillerIntegrationFactory.get_integration("NetCo"), NetCoIntegration)


def test_payment_is_accepted_into_the_daily_batch():
    result = NetCoIntegration().pay(
        "INTERNET", Decimal("250.5"), {"customer_number": "0223456789"}, "PL-1"
    )
    assert result["success"] is True
    assert result["status"] == "QUEUED"
    assert result["biller_reference"].startswith("NET-")
    assert lines(NetCoIntegration.batch_csv()) == [{
        "payment_reference": "PL-1",
        "biller_reference": result["biller_reference"],
        "service_code": "INTERNET",
        "customer_number": "0223456789",
        "amount": "250.50",
    }]


def test_closing_the_batch_returns_its_file_and_starts_a_new_one():
    netco = NetCoIntegration()
    netco.pay("INTERNET", Decimal("10"), {"customer_number": "1"}, "PL-1")
    netco.pay("INTERNET", Decimal("20"), {"customer_number": "2"}, "PL-2")
    sent = lines(NetCoIntegration.close_batch())
    assert [line["payment_reference"] for line in sent] == ["PL-1", "PL-2"]
    assert lines(NetCoIntegration.batch_csv()) == []


@pytest.mark.parametrize("amount, data, message", [
    (Decimal("0"), {"customer_number": "1"}, "Invalid payment amount"),
    (Decimal("10"), {}, "Customer number is required"),
])
def test_invalid_payment_is_refused_and_not_batched(amount, data, message):
    result = NetCoIntegration().pay("INTERNET", amount, data, "PL-1")
    assert result == {"success": False, "message": message}
    assert lines(NetCoIntegration.batch_csv()) == []


def test_netco_has_no_live_inquiry():
    with pytest.raises(BillerRefused, match="enter the amount manually"):
        BillerGatewayAdapter().inquire(NETCO, {"customer_number": "1"})


def test_adapter_pays_netco_and_the_requery_says_paid():
    class Sent:
        amount, fields = Decimal("99.00"), {"account_number": "0223456789"}
        reference, biller_reference = "PL-ADAPTER", None

    adapter = BillerGatewayAdapter()
    assert adapter.pay(NETCO, Sent).startswith("NET-")
    assert adapter.query(NETCO, Sent) is True


def test_netco_end_to_end_with_only_catalog_configuration():
    from app.main import app
    from tests.helpers import PASSWORD, login, staff_headers

    client = TestClient(app)
    admin = staff_headers(client, "ADMIN")
    support = staff_headers(client, "SUPPORT")

    # Configuration: the biller and its service, through the admin API.
    biller = client.post("/admin/billers", headers=admin, json={
        "code": "NETCO", "name": "NetCo", "protocol": "BATCH"}).json()
    service = client.post(f"/admin/billers/{biller['id']}/services", headers=admin, json={
        "name": "Internet", "min_amount": "5.00", "max_amount": "5000.00",
        "input_fields": ["account_number"]}).json()

    # US-8: no live inquiry, the customer enters the amount.
    inquiry = client.post("/bills/inquiry", json={
        "service_id": service["id"], "fields": {"account_number": "0223456789"}})
    assert inquiry.status_code == 400
    assert "daily batch" in inquiry.json()["detail"]

    client.post("/accounts", json={
        "full_name": "Omar Nabil", "phone": "01066660000", "password": PASSWORD})
    user = login(client, "01066660000")
    client.post("/wallet/top-ups", headers=user, json={
        "amount": "500.00", "card_number": "4111111111111111"})
    payment = client.post("/payments", headers=user | {"Idempotency-Key": "netco-1"}, json={
        "service_id": service["id"], "fields": {"account_number": "0223456789"},
        "amount": "199.00"}).json()
    assert payment["status"] == "COMPLETED"

    # The payment is in the batch file sent to NetCo ...
    batch = lines(NetCoIntegration.close_batch())
    assert [(b["payment_reference"], b["amount"]) for b in batch] == [
        (payment["reference"], "199.00")]

    # ... and NetCo's settlement file matches it in reconciliation.
    today = datetime.now(ZoneInfo("Africa/Cairo")).date().isoformat()
    report = client.post("/support/reconciliation", headers=support, json={
        "biller_code": "netco", "file_date": today,
        "content": f"reference,amount\n{payment['reference']},199.00\n"}).json()
    assert report["summary"] == {"MATCHED": 1}
