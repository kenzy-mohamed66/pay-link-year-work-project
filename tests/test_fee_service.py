
from datetime import date
from decimal import Decimal

import pytest

from app.services.fee_service import FeeService

def test_electricity_fixed_fee():
    service = FeeService()

    assert service.calculate_fee(
        "ElectroCo", Decimal("350")
    ) == Decimal("2.50")

def test_water_fixed_fee():
    service = FeeService()

    assert service.calculate_fee(
        "AquaCo", Decimal("100")
    ) == Decimal("2.50")

def test_mobile_percentage_fee():
    service = FeeService()

    assert service.calculate_fee(
        "TopUpNet", Decimal("200")
    ) == Decimal("3.000")

def test_mobile_minimum_fee():
    service = FeeService()

    assert service.calculate_fee(
        "TopUpNet", Decimal("20")
    ) == Decimal("1.00")

def test_internet_fee_up_to_200():
    service = FeeService()

    assert service.calculate_fee(
        "NetCo", Decimal("200")
    ) == Decimal("2.00")

def test_internet_fee_above_200():
    service = FeeService()

    assert service.calculate_fee(
        "NetCo", Decimal("250")
    ) == Decimal("4.00")

def test_active_promotion():
    service = FeeService(
        promo_biller="ElectroCo",
        promo_start_date=date(2026, 12, 1),
        promo_end_date=date(2026, 12, 31)
    )

    assert service.calculate_fee(
        "ElectroCo",
        Decimal("350"),
        today=date(2026, 12, 15)
    ) == Decimal("0.00")

def test_expired_promotion():
    service = FeeService(
        promo_biller="ElectroCo",
        promo_start_date=date(2026, 11, 1),
        promo_end_date=date(2026, 11, 30)
    )

    assert service.calculate_fee(
        "ElectroCo",
        Decimal("350"),
        today=date(2026, 12, 15)
    ) == Decimal("2.50")

def test_invalid_amount():
    service = FeeService()

    with pytest.raises(ValueError):
        service.calculate_fee("ElectroCo", Decimal("0"))