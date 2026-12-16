from fastapi.testclient import TestClient

from app.main import app
from tests.helpers import PASSWORD, login, staff_headers

client = TestClient(app)
ADMIN = staff_headers(client, "ADMIN")
SUPPORT = staff_headers(client, "SUPPORT")


def paid_customer(phone, code):
    biller = {"code": code, "name": code, "protocol": "REST"}
    biller_id = client.post("/admin/billers", json=biller, headers=ADMIN).json()["id"]
    service = {"name": "Bill", "min_amount": "5.00", "max_amount": "1000.00",
               "input_fields": ["meter_number"]}
    service_id = client.post(
        f"/admin/billers/{biller_id}/services", json=service, headers=ADMIN
    ).json()["id"]
    account = {"full_name": "Nour Adel", "phone": phone, "password": PASSWORD}
    client.post("/accounts", json=account)
    user = login(client, phone)
    card = {"amount": "500.00", "card_number": "4111111111111111"}
    client.post("/wallet/top-ups", json=card, headers=user)
    body = {"service_id": service_id, "fields": {"meter_number": "1"}, "amount": "100.00"}
    payment = client.post("/payments", json=body, headers=user | {"Idempotency-Key": "n-1"})
    return user, payment.json()["id"]


def test_customer_sees_own_notifications_and_support_sees_a_payment_s():
    user, payment_id = paid_customer("01033333333", "NOTIFYCO")
    mine = client.get("/notifications", headers=user).json()
    assert sorted(n["channel"] for n in mine) == ["PUSH", "SMS"]
    assert {n["status"] for n in mine} == {"SENT"}

    other, _ = paid_customer("01044444441", "NOTIFYTWO")
    assert len(client.get("/notifications", headers=other).json()) == 2
    assert len(client.get("/notifications", headers=user).json()) == 2  # not the other's

    url = f"/support/payments/{payment_id}/notifications"
    assert len(client.get(url, headers=SUPPORT).json()) == 2
    assert client.get(url, headers=user).status_code == 403


def test_notifications_need_a_login():
    assert client.get("/notifications").status_code == 401
