from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
ADMIN = {"X-User-Id": "admin", "X-Role": "ADMIN"}
SUPPORT = {"X-User-Id": "support", "X-Role": "SUPPORT"}
CARD = "4111111111111111"


def register(phone):
    body = {"full_name": "Mona Adel", "phone": phone}
    response = client.post("/accounts", json=body)
    assert response.status_code == 201
    return {"X-User-Id": response.json()["id"]}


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
    body = {"full_name": "Other", "phone": "01000000001"}
    assert client.post("/accounts", json=body).status_code == 400


def test_support_blocks_and_admin_verifies():
    user = register("01555555555")
    url = f"/support/accounts/{user['X-User-Id']}"
    assert client.post(f"{url}/block", headers=user | ADMIN).status_code == 403
    assert client.post(f"{url}/block", headers=SUPPORT).status_code == 200
    assert top_up(user).status_code == 403
    assert client.post(f"{url}/unblock", headers=SUPPORT).status_code == 200
    assert top_up(user).status_code == 201
    verify = f"/admin/accounts/{user['X-User-Id']}/verify"
    assert client.post(verify, headers=ADMIN).json()["verified"] is True


def test_agent_tops_up_a_customer_and_is_recorded():
    customer = register("01099999999")
    body = {"full_name": "Corner Shop", "phone": "01088888888"}
    agent_id = client.post("/admin/agents", json=body, headers=ADMIN).json()["id"]
    agent = {"X-User-Id": agent_id, "X-Role": "AGENT"}
    cash = {"customer_id": customer["X-User-Id"], "amount": "75.00"}

    assert client.post("/agent/top-ups", json=cash, headers=agent).status_code == 201
    history = client.get("/wallet/transactions", headers=customer).json()
    assert (history[0]["amount"], history[0]["agent_id"]) == ("75.00", agent_id)

    fake = customer | {"X-Role": "AGENT"}  # a customer claiming to be an agent
    assert client.post("/agent/top-ups", json=cash, headers=fake).status_code == 403
