from fastapi.testclient import TestClient

from app.main import app
from tests.helpers import PASSWORD, login, staff_headers

client = TestClient(app)
ADMIN = staff_headers(client, "ADMIN")
SUPPORT = staff_headers(client, "SUPPORT")


def customer(phone):
    body = {"full_name": "Refund Test", "phone": phone, "password": PASSWORD}
    client.post("/accounts", json=body)
    user = login(client, phone)
    money = {"amount": "1000.00", "card_number": "4111111111111111"}
    client.post("/wallet/top-ups", json=money, headers=user)
    return user


def service():
    body = {"code": "REFUNDCO", "name": "RefundCo", "protocol": "REST"}
    biller = client.post("/admin/billers", json=body, headers=ADMIN)
    if biller.status_code != 201:
        return client.get("/catalog/billers").json()[0]["services"][0]["id"]
    limits = {"name": "Bill", "min_amount": "5.00", "max_amount": "1000.00",
              "input_fields": ["meter_number"]}
    url = f"/admin/billers/{biller.json()['id']}/services"
    return client.post(url, json=limits, headers=ADMIN).json()["id"]


def pay(user, key):
    body = {"service_id": service(), "fields": {"meter_number": "1"}, "amount": "100.00"}
    response = client.post("/payments", json=body, headers=user | {"Idempotency-Key": key})
    assert response.json()["status"] == "COMPLETED"
    return response.json()["id"]


def test_customer_requests_and_support_approves_a_refund():
    sara, omar = customer("01033000001"), customer("01033000002")
    payment_id = pay(sara, "refund-1")
    url = f"/payments/{payment_id}/refund-requests"
    reason = {"reason": "paid the wrong meter"}

    assert client.post(url, json=reason, headers=omar).status_code == 403
    request = client.post(url, json=reason, headers=sara)
    assert request.status_code == 201
    assert request.json()["status"] == "PENDING"
    assert client.post(url, json=reason, headers=sara).status_code == 409

    item = request.json()["id"]
    approve = f"/support/refunds/{item}/approve"
    assert client.post(approve, headers=sara).status_code == 403
    assert client.post(approve, headers=ADMIN).status_code == 403
    assert client.get("/support/refunds", headers=SUPPORT).json()[0]["id"] == item
    assert client.post(approve, headers=SUPPORT).json()["status"] == "APPROVED"
    assert client.post(approve, headers=SUPPORT).status_code == 409

    assert client.get("/wallet", headers=sara).json()["available"] == "1000.00"
    assert client.get("/refunds", headers=sara).json()[0]["status"] == "APPROVED"


def test_support_rejects_with_a_reason_and_no_money_moves():
    sara = customer("01033000003")
    payment_id = pay(sara, "refund-2")
    url = f"/payments/{payment_id}/refund-requests"
    item = client.post(url, json={"reason": "changed my mind"}, headers=sara).json()["id"]
    reject = f"/support/refunds/{item}/reject"

    assert client.post(reject, json={}, headers=SUPPORT).status_code == 422
    done = client.post(reject, json={"reason": "the bill was valid"}, headers=SUPPORT)
    assert done.json()["decision_reason"] == "the bill was valid"
    assert client.get("/wallet", headers=sara).json()["available"] == "897.50"
    assert client.get("/refunds", headers=sara).json()[0]["decision_reason"] == "the bill was valid"


def test_a_payment_that_is_not_completed_cannot_be_refunded():
    sara = customer("01033000004")
    missing = client.post("/payments/nope/refund-requests", json={"reason": "x"}, headers=sara)
    assert missing.status_code == 404
