from datetime import datetime, timedelta, timezone

import pytest

from app.accounts.service import AccountError, AccountService
from app.dev_stubs import Audit

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def audit():
    return Audit()


@pytest.fixture
def accounts(audit):
    return AccountService(audit)


@pytest.fixture
def sara(accounts):
    return accounts.register("Sara Ali", "01012345678")


def test_new_customer_is_basic_and_not_blocked(accounts, sara):
    assert sara.role == "CUSTOMER"
    assert not accounts.is_verified(sara.id)
    assert not accounts.is_blocked(sara.id, NOW)


def test_phone_number_must_be_unique(accounts, sara):
    with pytest.raises(AccountError):
        accounts.register("Someone Else", sara.phone)


@pytest.mark.parametrize("phone", ["", "12345", "0101234567a"])
def test_bad_phone_number_is_refused(accounts, phone):
    with pytest.raises(AccountError):
        accounts.register("Sara Ali", phone)


def test_upgrade_is_audited(accounts, audit, sara):
    accounts.upgrade("admin-1", sara.id)
    assert accounts.is_verified(sara.id)
    assert audit.records[-1][:2] == ("admin-1", "ACCOUNT_VERIFIED")


def test_temporary_block_ends_by_itself(accounts, sara):
    accounts.block(sara.id, NOW + timedelta(minutes=10))
    assert accounts.is_blocked(sara.id, NOW + timedelta(minutes=9))
    assert not accounts.is_blocked(sara.id, NOW + timedelta(minutes=10))


def test_support_block_stays_until_removed(accounts, sara):
    accounts.block_by_support("support-1", sara.id)
    accounts.block(sara.id, NOW + timedelta(minutes=10))
    assert accounts.is_blocked(sara.id, NOW + timedelta(days=30))
    accounts.unblock("support-1", sara.id)
    assert not accounts.is_blocked(sara.id, NOW)
