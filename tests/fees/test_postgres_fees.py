import os
from datetime import date
from decimal import Decimal

import pytest

from app.fees.postgres import PostgresFees
from app.fees.service import FeeRule, Promotion

DSN = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DSN, reason="needs a PostgreSQL database")


def test_rules_and_promotion_are_stored():
    store = PostgresFees(DSN)
    assert store.rule("TOPUPNET").percent_rate == Decimal("1.50")  # from the migration

    rule = FeeRule("DBTEST", "FIXED", fixed_amount=Decimal("3.00"))
    store.save_rule(rule)
    store.save_rule(rule)  # saving again updates, it does not fail
    assert PostgresFees(DSN).rule("DBTEST") == rule

    promotion = Promotion("DBTEST", date(2026, 12, 1), date(2026, 12, 31))
    store.save_promotion(promotion)
    store.save_promotion(promotion)
    assert PostgresFees(DSN).promotion() == promotion
    store.delete_promotion()
    assert store.promotion() is None
