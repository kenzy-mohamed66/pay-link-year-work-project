
from decimal import Decimal

import pytest

from app.services.commission_service import CommissionService

def test_completed_payment_gets_40_percent_commission():
    service = CommissionService()

    result = service.calculate_commission(
        Decimal("2.50"),
        "COMPLETED"
    )

    assert result == Decimal("1.0000")

def test_failed_payment_gets_no_commission():
    service = CommissionService()

    result = service.calculate_commission(
        Decimal("2.50"),
        "FAILED"
    )

    assert result == Decimal("0.00")

def test_refunded_payment_gets_no_commission():
    service = CommissionService()

    result = service.calculate_commission(
        Decimal("2.50"),
        "REFUNDED"
    )

    assert result == Decimal("0.00")

def test_commission_is_calculated_from_service_fee():
    service = CommissionService()

    result = service.calculate_commission(
        Decimal("10.00"),
        "COMPLETED"
    )

    assert result == Decimal("4.0000")

def test_negative_service_fee_is_rejected():
    service = CommissionService()

    with pytest.raises(ValueError):
        service.calculate_commission(
            Decimal("-2.50"),
            "COMPLETED"
        )