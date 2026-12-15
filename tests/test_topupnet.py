
from decimal import Decimal

from app.integrations.topupnet import TopUpNetIntegration


def test_topupnet_payment():

    integration = TopUpNetIntegration()

    result = integration.pay(
        service_code="MOBILE_RECHARGE",
        amount=Decimal("100"),
        customer_data={"customer_number": "01012345678"}
    )

    assert result["success"] is True
    assert result["status"] == "PENDING"
    assert result["biller"] == "TopUpNet"


def test_topupnet_success_callback():

    integration = TopUpNetIntegration()

    result = integration.handle_callback({
        "biller_reference": "TOP-123456",
        "status": "SUCCESS"
    })

    assert result["success"] is True
    assert result["status"] == "COMPLETED"


def test_topupnet_failed_callback():

    integration = TopUpNetIntegration()

    result = integration.handle_callback({
        "biller_reference": "TOP-123456",
        "status": "FAILED"
    })

    assert result["success"] is True
    assert result["status"] == "FAILED"


def test_topupnet_invalid_callback():

    integration = TopUpNetIntegration()

    result = integration.handle_callback({
        "biller_reference": "TOP-123456",
        "status": "UNKNOWN"
    })

    assert result["success"] is False


def test_topupnet_missing_customer_number():

    integration = TopUpNetIntegration()

    result = integration.pay(
        service_code="MOBILE_RECHARGE",
        amount=Decimal("100"),
        customer_data={}
    )

    assert result["success"] is False
