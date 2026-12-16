
from datetime import datetime, timedelta

from app.services.fraud_service import FraudService

def test_first_five_attempts_are_allowed():
    service = FraudService()
    now = datetime(2026, 12, 15, 10, 0, 0)

    for second in range(5):
        result = service.record_attempt(
            "account-1",
            now + timedelta(seconds=second)
        )
        assert result is True

def test_sixth_attempt_blocks_account():
    service = FraudService()
    now = datetime(2026, 12, 15, 10, 0, 0)

    for second in range(5):
        service.record_attempt(
            "account-1",
            now + timedelta(seconds=second)
        )

    result = service.record_attempt(
        "account-1",
        now + timedelta(seconds=5)
    )

    assert result is False
    assert service.is_blocked(
        "account-1",
        now + timedelta(seconds=5)
    ) is True

def test_blocked_account_cannot_make_payment():
    service = FraudService()
    now = datetime(2026, 12, 15, 10, 0, 0)

    for second in range(6):
        service.record_attempt(
            "account-1",
            now + timedelta(seconds=second)
        )

    result = service.record_attempt(
        "account-1",
        now + timedelta(seconds=7)
    )

    assert result is False

def test_account_unblocks_after_ten_minutes():
    service = FraudService()
    now = datetime(2026, 12, 15, 10, 0, 0)

    for second in range(6):
        service.record_attempt(
            "account-1",
            now + timedelta(seconds=second)
        )

    after_ten_minutes = now + timedelta(minutes=10, seconds=6)

    assert service.is_blocked(
        "account-1",
        after_ten_minutes
    ) is False

def test_attempts_outside_sixty_seconds_do_not_count():
    service = FraudService()
    now = datetime(2026, 12, 15, 10, 0, 0)

    for second in range(5):
        service.record_attempt(
            "account-1",
            now + timedelta(seconds=second)
        )

    result = service.record_attempt(
        "account-1",
        now + timedelta(seconds=61)
    )

    assert result is True

def test_accounts_are_tracked_separately():
    service = FraudService()
    now = datetime(2026, 12, 15, 10, 0, 0)

    for second in range(5):
        service.record_attempt(
            "account-1",
            now + timedelta(seconds=second)
        )

    result = service.record_attempt(
        "account-2",
        now + timedelta(seconds=5)
    )

    assert result is True