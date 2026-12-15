
from datetime import datetime

import pytest

from app.services.account_service import AccountService

def test_add_account():
    service = AccountService()

    service.add_account("ACC-101")

    assert service.accounts["ACC-101"]["is_blocked"] is False

def test_block_account():
    service = AccountService()
    service.add_account("ACC-101")

    result = service.block_account(
        "ACC-101",
        "SUPPORT-01",
        "Suspicious activity"
    )

    assert result["is_blocked"] is True

def test_unblock_account():
    service = AccountService()
    service.add_account("ACC-101")

    service.block_account(
        "ACC-101",
        "SUPPORT-01",
        "Suspicious activity"
    )

    result = service.unblock_account(
        "ACC-101",
        "SUPPORT-01",
        "Issue resolved"
    )

    assert result["is_blocked"] is False

def test_block_creates_audit_log():
    service = AccountService()
    service.add_account("ACC-101")

    service.block_account(
        "ACC-101",
        "SUPPORT-01",
        "Suspicious activity"
    )

    logs = service.get_audit_logs("ACC-101")

    assert len(logs) == 1
    assert logs[0]["action"] == "BLOCK"
    assert logs[0]["performed_by"] == "SUPPORT-01"
    assert logs[0]["reason"] == "Suspicious activity"
    assert isinstance(logs[0]["timestamp"], datetime)

def test_unblock_creates_audit_log():
    service = AccountService()
    service.add_account("ACC-101")

    service.block_account(
        "ACC-101",
        "SUPPORT-01",
        "Suspicious activity"
    )

    service.unblock_account(
        "ACC-101",
        "SUPPORT-01",
        "Issue resolved"
    )

    logs = service.get_audit_logs("ACC-101")

    assert len(logs) == 2
    assert logs[1]["action"] == "UNBLOCK"

def test_cannot_block_already_blocked_account():
    service = AccountService()
    service.add_account("ACC-101")

    service.block_account(
        "ACC-101",
        "SUPPORT-01",
        "Suspicious activity"
    )

    with pytest.raises(ValueError, match="already blocked"):
        service.block_account(
            "ACC-101",
            "SUPPORT-01",
            "Another reason"
        )

def test_cannot_unblock_active_account():
    service = AccountService()
    service.add_account("ACC-101")

    with pytest.raises(ValueError, match="not blocked"):
        service.unblock_account(
            "ACC-101",
            "SUPPORT-01",
            "Issue resolved"
        )

def test_cannot_block_non_existing_account():
    service = AccountService()

    with pytest.raises(ValueError, match="Account not found"):
        service.block_account(
            "UNKNOWN",
            "SUPPORT-01",
            "Suspicious activity"
        )

def test_missing_support_user_is_rejected():
    service = AccountService()
    service.add_account("ACC-101")

    with pytest.raises(ValueError, match="Support user ID is required"):
        service.block_account(
            "ACC-101",
            "",
            "Suspicious activity"
        )

def test_audit_logs_are_separated_by_account():
    service = AccountService()

    service.add_account("ACC-101")
    service.add_account("ACC-102")

    service.block_account(
        "ACC-101",
        "SUPPORT-01",
        "Suspicious activity"
    )

    assert len(service.get_audit_logs("ACC-101")) == 1
    assert len(service.get_audit_logs("ACC-102")) == 0