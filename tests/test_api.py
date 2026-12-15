import pytest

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
