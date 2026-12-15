
from decimal import Decimal

import pytest

from app.services.limit_service import LimitService

def test_basic_payment_within_daily_limit():
    service = LimitService()

    assert service.validate_payment(
        Decimal("500"),
        Decimal("4000"),
        "BASIC"
    ) is True

def test_basic_payment_exceeds_daily_limit():
    service = LimitService()

    with pytest.raises(ValueError, match="Daily payment limit exceeded"):
        service.validate_payment(
            Decimal("1500"),
            Decimal("4000"),
            "BASIC"
        )

def test_verified_payment_within_daily_limit():
    service = LimitService()

    assert service.validate_payment(
        Decimal("5000"),
        Decimal("20000"),
        "VERIFIED"
    ) is True

def test_verified_payment_exceeds_daily_limit():
    service = LimitService()

    with pytest.raises(ValueError, match="Daily payment limit exceeded"):
        service.validate_payment(
            Decimal("10000"),
            Decimal("25000"),
            "VERIFIED"
        )

def test_payment_below_minimum():
    service = LimitService()

    with pytest.raises(ValueError, match="minimum"):
        service.validate_payment(
            Decimal("4"),
            Decimal("0"),
            "BASIC"
        )

def test_payment_above_maximum():
    service = LimitService()

    with pytest.raises(ValueError, match="maximum"):
        service.validate_payment(
            Decimal("10001"),
            Decimal("0"),
            "VERIFIED"
        )

def test_payment_at_minimum_is_allowed():
    service = LimitService()

    assert service.validate_payment(
        Decimal("5"),
        Decimal("0"),
        "BASIC"
    ) is True

def test_payment_at_maximum_is_allowed():
    service = LimitService()

    assert service.validate_payment(
        Decimal("10000"),
        Decimal("0"),
        "VERIFIED"
    ) is True

def test_invalid_verification_level():
    service = LimitService()

    with pytest.raises(ValueError, match="Invalid verification level"):
        service.validate_payment(
            Decimal("100"),
            Decimal("0"),
            "UNKNOWN"
        )