
from decimal import Decimal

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
    assert result["request_payload"]["amount"] == "500"


def test_electroco_missing_customer_number():
    integration = ElectroCoIntegration()

    result = integration.pay(
        service_code="ELECTRICITY",
        amount=Decimal("500"),
        customer_data={}
    )

    assert result["success"] is False
