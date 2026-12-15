
from datetime import datetime, timedelta

import pytest

from app.services.support_service import SupportService

def test_add_and_search_payment():
    service = SupportService()

    service.add_payment(
        "PAY-123",
        {
            "amount": 350,
            "status": "COMPLETED"
        }
    )

    result = service.search_payment("PAY-123")

    assert result["payment_reference"] == "PAY-123"
    assert result["amount"] == 350
    assert result["status"] == "COMPLETED"

def test_search_non_existing_payment():
    service = SupportService()

    with pytest.raises(ValueError, match="Payment not found"):
        service.search_payment("UNKNOWN")

def test_add_payment_event():
    service = SupportService()

    service.add_payment("PAY-123", {"status": "PENDING"})

    service.add_payment_event(
        "PAY-123",
        "PAYMENT_CREATED",
        "Payment was created"
    )

    history = service.get_payment_history("PAY-123")

    assert len(history) == 1
    assert history[0]["event"] == "PAYMENT_CREATED"
    assert isinstance(history[0]["timestamp"], datetime)

def test_payment_history_is_chronological():
    service = SupportService()

    service.add_payment("PAY-123", {"status": "COMPLETED"})

    now = datetime(2026, 12, 15, 10, 0, 0)

    service.payments["PAY-123"]["events"] = [
        {
            "event": "PAYMENT_COMPLETED",
            "details": "",
            "timestamp": now + timedelta(minutes=2)
        },
        {
            "event": "PAYMENT_CREATED",
            "details": "",
            "timestamp": now
        }
    ]

    history = service.get_payment_history("PAY-123")

    assert history[0]["event"] == "PAYMENT_CREATED"
    assert history[1]["event"] == "PAYMENT_COMPLETED"

def test_add_event_to_non_existing_payment():
    service = SupportService()

    with pytest.raises(ValueError, match="Payment not found"):
        service.add_payment_event(
            "UNKNOWN",
            "PAYMENT_FAILED"
        )

def test_empty_payment_reference():
    service = SupportService()

    with pytest.raises(ValueError, match="Payment reference is required"):
        service.add_payment("", {"status": "PENDING"})