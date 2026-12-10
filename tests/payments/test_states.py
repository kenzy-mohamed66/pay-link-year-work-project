import pytest

from app.payments.model import InvalidTransition, Payment, Status

ALLOWED = {
    ("INITIATED", "hold_funds"): "FUNDS_HELD",
    ("INITIATED", "reject"): "REJECTED",
    ("FUNDS_HELD", "send"): "SENT_TO_BILLER",
    ("SENT_TO_BILLER", "confirm"): "COMPLETED",
    ("SENT_TO_BILLER", "refuse"): "FAILED",
    ("SENT_TO_BILLER", "time_out"): "UNKNOWN",
    ("UNKNOWN", "confirm"): "COMPLETED",
    ("UNKNOWN", "refuse"): "FAILED",
    ("FAILED", "refund"): "REFUNDED",
}
EVENTS = ["hold_funds", "reject", "send", "confirm", "refuse", "time_out", "refund"]


@pytest.mark.parametrize("start", [s.value for s in Status])
@pytest.mark.parametrize("event", EVENTS)
def test_only_the_transitions_of_section_2_5_are_allowed(start, event):
    payment = Payment(status=Status(start))
    target = ALLOWED.get((start, event))
    if target:
        getattr(payment, event)()
        assert payment.status.value == target
        assert payment.history[-1][:2] == (start, target)
    else:
        with pytest.raises(InvalidTransition):
            getattr(payment, event)()
        assert payment.status.value == start
        assert payment.history == []
