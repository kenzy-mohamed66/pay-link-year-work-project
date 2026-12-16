from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from app.main import app
from tests.helpers import PASSWORD, login, staff_headers

client = TestClient(app)
ADMIN = staff_headers(client, "ADMIN")
SUPPORT = staff_headers(client, "SUPPORT")
TODAY = datetime.now(ZoneInfo("Africa/Cairo")).date().isoformat()


def completed_payment():
    biller = {"code": "RECONCO", "name": "ReconCo", "protocol": "BATCH"}
    biller_id = client.post("/admin/billers", json=biller, headers=ADMIN).json()["id"]
    service = {"name": "Bill", "min_amount": "5.00", "max_amount": "1000.00",
               "input_fields": ["meter_number"]}
    service_id = client.post(
        f"/admin/billers/{biller_id}/services", json=service, headers=ADMIN
    ).json()["id"]
    account = {"full_name": "Rana Adel", "phone": "01055550000", "password": PASSWORD}
    client.post("/accounts", json=account)
    user = login(client, "01055550000")
    card = {"amount": "500.00", "card_number": "4111111111111111"}
    client.post("/wallet/top-ups", json=card, headers=user)
    body = {"service_id": service_id, "fields": {"meter_number": "1"}, "amount": "100.00"}
    payment = client.post("/payments", json=body, headers=user | {"Idempotency-Key": "r-1"})
    assert payment.json()["status"] == "COMPLETED"
    return user, payment.json()["reference"]


def upload(content, headers=SUPPORT, biller="reconco"):
    body = {"biller_code": biller, "file_date": TODAY, "content": content}
    return client.post("/support/reconciliation", json=body, headers=headers)


def test_support_uploads_a_settlement_file_and_gets_the_report():
    user, reference = completed_payment()
    response = upload(f"reference,amount\n{reference},100.00\nPL-NOPE,5.00\n")
    assert response.status_code == 201
    report = response.json()
    assert report["biller_code"] == "RECONCO"
    assert report["summary"] == {"MATCHED": 1, "MISSING_IN_PAYLINK": 1}
    assert report["needs_review"] == 1

    assert client.get(f"/support/reconciliation/{report['id']}", headers=SUPPORT).json() == report
    listed = client.get("/support/reconciliation", headers=SUPPORT).json()
    assert report["id"] in [f["id"] for f in listed]

    flagged = next(i for i in report["items"] if i["result"] == "MISSING_IN_PAYLINK")
    url = f"/support/reconciliation/items/{flagged['id']}/review"
    assert client.post(url, headers=SUPPORT).json()["reviewed"] is True
    again = client.get(f"/support/reconciliation/{report['id']}", headers=SUPPORT).json()
    assert again["needs_review"] == 0


def test_malformed_file_is_refused_with_400():
    assert upload("not,a,settlement,file\n").status_code == 400


def test_unknown_report_is_404():
    assert client.get("/support/reconciliation/nope", headers=SUPPORT).status_code == 404


def test_reconciliation_is_for_staff_only():
    customer = staff_headers(client, "CUSTOMER")
    assert upload("reference,amount\n", headers=customer).status_code == 403
    assert client.get("/support/reconciliation", headers=customer).status_code == 403
    assert client.get("/support/reconciliation").status_code == 401
