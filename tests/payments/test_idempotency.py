"""Hard case #1 (US-14, US-15): the same payment sent twice is charged once."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal

import pytest

from app.payments.service import IdempotencyConflict, MissingKey
from tests.payments.conftest import request


def test_repeated_request_returns_first_result_and_charges_once(world):
    service = world.service()
    first = service.pay(request())
    second = service.pay(request())
    assert second.id == first.id
    assert world.biller.calls == 1
    assert world.wallet.available == Decimal("647.50")


def test_simultaneous_duplicates_create_one_payment(world):
    world.biller.delay = 0.05
    service = world.service()
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: service.pay(request()), range(8)))
    assert len({payment.id for payment in results}) == 1
    assert world.biller.calls == 1


def test_same_key_with_different_amount_is_a_conflict(world):
    service = world.service()
    first = service.pay(request())
    with pytest.raises(IdempotencyConflict):
        service.pay(request(amount=Decimal("500.00")))
    assert service.get(first.id).amount == Decimal("350.00")


def test_key_is_scoped_to_the_customer(world):
    service = world.service()
    assert service.pay(request()).id != service.pay(request(customer_id="omar")).id


def test_key_can_be_used_again_after_it_expires(world):
    service = world.service()
    first = service.pay(request())
    first.key_expires_at -= timedelta(hours=25)
    assert service.pay(request()).id != first.id


def test_request_without_key_is_refused(world):
    with pytest.raises(MissingKey):
        world.service().pay(request(idempotency_key=""))
