import pytest
from app.wiring import payments
from uuid import uuid4

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from tests.helpers import PASSWORD, login, staff_headers  # noqa: E402

client = TestClient(app)
ADMIN = staff_headers(client, "ADMIN")


def test_create_biller_then_inquire_pay_and_repeat():
    biller = client.post(
        "/admin/billers",
        json={"code": "ELECTROCO", "name": "ElectroCo", "protocol": "REST"},
        headers=ADMIN,
    ).json()
    service = client.post(
        f"/admin/billers/{biller['id']}/services",
        json={
            "name": "Electricity",
            "min_amount": "5.00",
            "max_amount": "10000.00",
            "input_fields": ["meter_number"],
        },
        headers=ADMIN,
    ).json()
    body = {"service_id": service["id"], "fields": {"meter_number": "123"}}
    assert client.post("/bills/inquiry", json=body).json()["total"] == "352.50"

    account = {"full_name": "Sara Ali", "phone": "01012345678", "password": PASSWORD}
    client.post("/accounts", json=account)
    user = login(client, "01012345678")
    money = {"amount": "500.00", "card_number": "4111111111111111"}
    client.post("/wallet/top-ups", json=money, headers=user)
    headers = {**user, "Idempotency-Key": "k1"}
    body["amount"] = "350.00"
    first = client.post("/payments", json=body, headers=headers)
    second = client.post("/payments", json=body, headers=headers)
    assert first.status_code == 201
    assert first.json()["status"] == "COMPLETED"
    assert second.json()["id"] == first.json()["id"]

    payment_url = f"/payments/{first.json()['id']}"
    assert len(client.get(f"{payment_url}/history", headers=headers).json()) == 3
    other = staff_headers(client, "CUSTOMER")
    assert client.get(payment_url, headers=other).status_code == 404


def test_catalog_changes_need_the_admin_role():
    response = client.post(
        "/admin/billers",
        json={"code": "X", "name": "X", "protocol": "REST"},
        headers=staff_headers(client, "CUSTOMER"),
    )
    assert response.status_code == 403


def test_topupnet_callback_and_duplicate_protection():
    # 1. Create TopUpNet biller
    biller = client.post(
        "/admin/billers",
        json={
            "code": "TOPUPNET",
            "name": "TopUpNet",
            "protocol": "REST",
        },
        headers=ADMIN,
    ).json()

    # 2. Create a mobile recharge service
    service = client.post(
        f"/admin/billers/{biller['id']}/services",
        json={
            "name": "Mobile Recharge",
            "min_amount": "5.00",
            "max_amount": "10000.00",
            "input_fields": ["customer_number"],
        },
        headers=ADMIN,
    ).json()

    # 3. Create a customer account
    phone = "010" + str(uuid4().int)[:8]
    account = {
        "full_name": "TopUpNet Test",
        "phone": phone,
        "password": PASSWORD,
    }
    client.post("/accounts", json=account)
    user = login(client, phone)

    # 4. Add money to the wallet
    client.post(
        "/wallet/top-ups",
        json={
            "amount": "500.00",
            "card_number": "4111111111111111",
        },
        headers=user,
    )

    # 5. Make a TopUpNet payment
    response = client.post(
        "/payments",
        json={
            "service_id": service["id"],
            "fields": {"customer_number": "01012345678"},
            "amount": "100.00",
        },
        headers={**user, "Idempotency-Key": "topupnet-test-1"},
    )

    assert response.status_code == 201
    assert response.json()["status"] == "SENT_TO_BILLER"

    # 6. Find the generated biller reference
    payment_id = response.json()["id"]
    payment = payments.get(payment_id)
    biller_reference = payment.biller_reference

    assert biller_reference is not None

    callback = {
        "biller_reference": biller_reference,
        "status": "SUCCESS",
    }

    # 7. First callback should complete the payment
    first = client.post(
        "/billers/topupnet/callback",
        json=callback,
    )

    assert first.status_code == 200
    assert first.json()["status"] == "COMPLETED"
    assert first.json()["duplicate"] is False

    # Save history before sending the duplicate
    history_before = client.get(
        f"/payments/{payment_id}/history",
        headers=user,
    ).json()

    # 8. Sending the same callback again must not settle twice
    second = client.post(
        "/billers/topupnet/callback",
        json=callback,
    )

    assert second.status_code == 200
    assert second.json()["duplicate"] is True

    history_after = client.get(
        f"/payments/{payment_id}/history",
        headers=user,
    ).json()

    assert history_after == history_before

    # 9. A contradictory callback must be rejected
    contradictory = client.post(
        "/billers/topupnet/callback",
        json={
            "biller_reference": biller_reference,
            "status": "FAILED",
        },
    )

    assert contradictory.status_code == 409