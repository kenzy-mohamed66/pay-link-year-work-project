"""Admin endpoints for fee rules and the promotion (FR-24)."""
from fastapi.testclient import TestClient

from app.main import app
from tests.helpers import staff_headers

client = TestClient(app)
ADMIN = staff_headers(client, "ADMIN")


def test_admin_changes_a_fee_rule():
    body = {"fee_type": "FIXED", "fixed_amount": "3.00"}
    assert client.put("/admin/fee-rules/testco", json=body, headers=ADMIN).status_code == 200
    rules = client.get("/admin/fee-rules", headers=ADMIN).json()
    assert {"TESTCO": "3.00"} == {
        r["biller_code"]: r["fixed_amount"] for r in rules if r["biller_code"] == "TESTCO"
    }


def test_bad_rule_is_refused():
    body = {"fee_type": "FIXED"}
    assert client.put("/admin/fee-rules/testco", json=body, headers=ADMIN).status_code == 400


def test_admin_sets_and_removes_the_promotion():
    body = {"biller_code": "testco", "start_date": "2026-12-01", "end_date": "2026-12-31"}
    assert client.put("/admin/promotion", json=body, headers=ADMIN).status_code == 200
    saved = client.get("/admin/promotion", headers=ADMIN).json()
    assert saved["biller_code"] == "TESTCO"
    assert client.delete("/admin/promotion", headers=ADMIN).status_code == 204
    assert client.get("/admin/promotion", headers=ADMIN).json() is None


def test_fee_endpoints_need_the_admin_role():
    customer = staff_headers(client, "CUSTOMER")
    assert client.get("/admin/fee-rules", headers=customer).status_code == 403
    assert client.delete("/admin/promotion", headers=customer).status_code == 403
