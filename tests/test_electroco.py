
from decimal import Decimal
import hashlib
import hmac
import json

from app.integrations.electroco import ElectroCoIntegration

def test_electroco_payment():
    integration = ElectroCoIntegration()

    result = integration.pay(
        service_code="ELECTRICITY",
        amount=Decimal("500"),
        customer_data={"customer_number": "12345"}
    )

    assert result["success"] is True
    assert result["biller"] == "ElectroCo"
    assert result["api_version"] == "v2"

    payload = result["request_payload"]

    # Verify v2 field names
    assert payload["serviceCode"] == "ELECTRICITY"
    assert payload["amountPiasters"] == 50000
    assert payload["customerNumber"] == "12345"

    # Old v1 field names must not exist
    assert "service_code" not in payload
    assert "amount" not in payload
    assert "customer_number" not in payload

    # Verify request signature
    signature = payload.pop("signature")

    canonical_payload = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":")
    )

    expected_signature = hmac.new(
        integration.SIGNING_SECRET.encode("utf-8"),
        canonical_payload.encode("utf-8"),
        hashlib.sha256
    ).hexdigest()

    assert hmac.compare_digest(signature, expected_signature)

def test_electroco_missing_customer_number():
    integration = ElectroCoIntegration()

    result = integration.pay(
        service_code="ELECTRICITY",
        amount=Decimal("500"),
        customer_data={}
    )

    assert result["success"] is False
    assert result["message"] == "Customer number is required"

def test_electroco_invalid_amount():
    integration = ElectroCoIntegration()

    result = integration.pay(
        service_code="ELECTRICITY",
        amount=Decimal("0"),
        customer_data={"customer_number": "12345"}
    )

    assert result["success"] is False
    assert result["message"] == "Invalid payment amount"

def test_electroco_decimal_amount_conversion():
    integration = ElectroCoIntegration()

    result = integration.pay(
        service_code="ELECTRICITY",
        amount=Decimal("150.50"),
        customer_data={"customer_number": "12345"}
    )

    assert result["request_payload"]["amountPiasters"] == 15050