
from decimal import Decimal
import xml.etree.ElementTree as ET

from app.integrations.aquaco import AquaCoIntegration

def test_aquaco_payment():

    integration = AquaCoIntegration()

    result = integration.pay(
        service_code="WATER",
        amount=Decimal("300"),
        customer_data={"customer_number": "12345"}
    )

    assert result["success"] is True
    assert result["biller"] == "AquaCo"

    # Check that request payload is valid XML
    root = ET.fromstring(result["request_payload"])

    assert root.find("./Body/MakePayment/ServiceCode").text == "WATER"
    assert root.find("./Body/MakePayment/Amount").text == "300"

def test_aquaco_missing_customer_number():

    integration = AquaCoIntegration()

    result = integration.pay(
        service_code="WATER",
        amount=Decimal("300"),
        customer_data={}
    )

    assert result["success"] is False