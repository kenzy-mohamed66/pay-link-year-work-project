"""Hard cases #3 and #4 with the real wallet inside the payment flow."""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest

from app.payments.model import Status
from app.wallet.service import WalletService
from tests.payments.conftest import World, request


@pytest.fixture
def world():
    world = World()
    world.wallet = WalletService()
    world.wallet.top_up("sara", Decimal("1000.00"))
    return world


def test_biller_refusal_releases_the_hold_once(world):
    world.biller.refuse_with = "E42 meter closed"
    service = world.service()
    payment = service.pay(request())
    service.resolve(payment.id, paid=False)  # the same answer again

    assert payment.status is Status.REFUNDED
    assert payment.failure_reason == "E42 meter closed"
    assert world.wallet.available("sara") == Decimal("1000.00")
    assert world.wallet.held("sara") == Decimal("0")
    assert world.wallet.available("PAYLINK") == Decimal("0")


def test_two_payments_at_once_only_one_succeeds(world):
    world.biller.delay = 0.05
    service = world.service()
    requests = [
        request(amount=Decimal("600.00"), idempotency_key=key) for key in ("a", "b")
    ]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(service.pay, requests))

    assert sorted(p.status.value for p in results) == ["COMPLETED", "REJECTED"]
    assert world.wallet.available("sara") == Decimal("397.50")
    assert world.wallet.held("sara") == Decimal("0")
