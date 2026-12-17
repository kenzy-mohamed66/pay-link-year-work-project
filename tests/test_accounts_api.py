from fastapi.testclient import TestClient

from app.main import app
from tests.helpers import PASSWORD, login, staff_headers

client = TestClient(app)
ADMIN = staff_headers(client, "ADMIN")
SUPPORT = staff_headers(client, "SUPPORT")
IDS = {}
CARD = "4111111111111111"


def register(phone):
    body = {"full_name": "Mona Adel", "phone": phone, "password": PASSWORD}
    response = client.post("/accounts", json=body)
    assert response.status_code == 201
    user = login(client, phone)
    IDS[user["Authorization"]] = response.json()["id"]
    return user


def top_up(user, amount="100.00", card=CARD):
    body = {"amount": amount, "card_number": card}
    return client.post("/wallet/top-ups", json=body, headers=user)


def test_register_top_up_and_read_the_wallet():
    user = register("01111111111")
    assert top_up(user).status_code == 201
    assert top_up(user, "50.00").status_code == 201
    wallet = client.get("/wallet", headers=user).json()
    assert wallet == {"available": "150.00", "held": "0.00"}
    history = client.get("/wallet/transactions", headers=user).json()
    assert [t["amount"] for t in history] == ["50.00", "100.00"]  # newest first


def test_bad_top_ups_change_nothing():
    user = register("01222222222")
    assert top_up(user, "-5.00").status_code == 422
    assert top_up(user, card="4111111111110000").status_code == 402  # declined
    assert client.get("/wallet", headers=user).json()["available"] == "0.00"


def test_phone_cannot_be_registered_twice():
    register("01000000001")
    body = {"full_name": "Other", "phone": "01000000001", "password": PASSWORD}
    assert client.post("/accounts", json=body).status_code == 400


def test_support_blocks_and_admin_verifies():
    user = register("01555555555")
    url = f"/support/accounts/{IDS[user['Authorization']]}"
    assert client.post(f"{url}/block", headers=user).status_code == 403
    assert client.post(f"{url}/block", headers=SUPPORT).status_code == 200
    assert top_up(user).status_code == 403
    assert client.post(f"{url}/unblock", headers=SUPPORT).status_code == 200
    assert top_up(user).status_code == 201
    verify = f"/admin/accounts/{IDS[user['Authorization']]}/verify"
    assert client.post(verify, headers=ADMIN).json()["verified"] is True


def add_agent(phone):
    body = {"full_name": "Corner Shop", "phone": phone, "password": PASSWORD}
    agent_id = client.post("/admin/agents", json=body, headers=ADMIN).json()["id"]
    return agent_id, login(client, phone)


def test_agent_tops_up_a_customer_and_is_recorded():
    customer = register("01099999999")
    agent_id, agent = add_agent("01088888888")
    cash = {"customer_id": IDS[customer["Authorization"]], "amount": "75.00"}

    assert client.post("/agent/top-ups", json=cash, headers=agent).status_code == 201
    history = client.get("/wallet/transactions", headers=customer).json()
    assert (history[0]["amount"], history[0]["agent_id"]) == ("75.00", agent_id)
    assert client.post("/agent/top-ups", json=cash, headers=customer).status_code == 403


def test_made_up_headers_and_wrong_passwords_are_refused():
    register("01077777777")
    fake = {"X-User-Id": "admin", "X-Role": "ADMIN"}
    assert client.post("/admin/agents", json={}, headers=fake).status_code == 401
    forged = {"Authorization": "Bearer abc.def"}
    assert client.get("/wallet", headers=forged).status_code == 401
    wrong = {"phone": "01077777777", "password": "not-the-password"}
    assert client.post("/auth/login", json=wrong).status_code == 401


def test_agent_pays_a_bill_and_earns_commission():
    customer = register("01066666666")
    top_up(customer, "500.00")
    _, agent = add_agent("01055555551")
    biller = {"code": "AGENTCO", "name": "AgentCo", "protocol": "REST"}
    biller_id = client.post("/admin/billers", json=biller, headers=ADMIN).json()["id"]
    service = {"name": "Bill", "min_amount": "5.00", "max_amount": "1000.00",
               "input_fields": ["meter_number"]}
    url = f"/admin/billers/{biller_id}/services"
    service_id = client.post(url, json=service, headers=ADMIN).json()["id"]
    code = client.post("/wallet/agent-code", headers=customer).json()["code"]
    body = {"service_id": service_id, "fields": {"meter_number": "1"},
            "amount": "100.00", "customer_code": code}
    headers = agent | {"Idempotency-Key": "agent-1"}

    payment = client.post("/agent/payments", json=body, headers=headers)

    assert payment.json()["status"] == "COMPLETED"
    wallet = client.get("/wallet", headers=customer).json()
    assert wallet["available"] == "397.50"
    assert client.get("/agent/wallet", headers=agent).json()["available"] == "1.00"
    body["customer_code"] = customer["Authorization"].split()[1]  # a login token
    assert client.post("/agent/payments", json=body, headers=headers).status_code == 401


def test_admin_changes_a_limit_while_the_app_runs():
    customer = register("01044444444")
    url = "/admin/rules/basic_daily_limit"
    assert client.put(url, json={"value": "1"}, headers=customer).status_code == 403
    assert client.put(url, json={"value": "-1"}, headers=ADMIN).status_code == 400
    assert client.put(url, json={"value": "abc"}, headers=ADMIN).status_code == 400
    assert client.put(url, json={"value": "4000"}, headers=ADMIN).status_code == 200
    rules = client.get("/admin/rules", headers=ADMIN).json()
    assert rules["basic_daily_limit"] == "4000"
    client.put(url, json={"value": "5000"}, headers=ADMIN)
