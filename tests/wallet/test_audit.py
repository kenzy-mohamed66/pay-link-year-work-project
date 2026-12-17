"""FR-25: every money movement leaves an audit record."""
from decimal import Decimal

from app.dev_stubs import Audit
from app.payments.model import Payment
from app.wallet.service import WalletService


def test_hold_charge_fee_and_commission_are_audited_once():
    audit = Audit()
    wallet = WalletService(audit=audit)
    wallet.top_up("sara", Decimal("500.00"))
    bill = Payment(customer_id="sara", amount=Decimal("100.00"),
                   fee=Decimal("2.50"), agent_id="agent-1")
    wallet.hold(bill)
    wallet.capture(bill)
    wallet.capture(bill)
    actions = [record[1] for record in audit.records]
    assert actions == ["HOLD", "CHARGE", "COMMISSION", "FEE_INCOME"]
    assert bill.reference in audit.records[0][4]


def test_release_is_audited_once():
    audit = Audit()
    wallet = WalletService(audit=audit)
    wallet.top_up("sara", Decimal("500.00"))
    bill = Payment(customer_id="sara", amount=Decimal("100.00"))
    wallet.hold(bill)
    wallet.release(bill)
    wallet.release(bill)
    assert [record[1] for record in audit.records] == ["HOLD", "HOLD_RELEASE"]
