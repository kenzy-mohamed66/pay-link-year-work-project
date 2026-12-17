"""Command pattern for retries: QueryBiller (command) and RetryInvoker (invoker)."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import pytest

from app.payments.retries import QueryBiller, RetryCommand, RetryInvoker

START = datetime(2026, 12, 17, 10, 0, tzinfo=timezone.utc)
DELAYS = [timedelta(minutes=m) for m in (1, 5, 15)]


@dataclass
class Unknown:
    service_id: str = "electricity"
    reference: str = "PL-1"
    retry_count: int = 0
    next_retry_at: datetime = START + DELAYS[0]


class Answer(RetryCommand):
    """A command that returns fixed answers, one per run."""

    def __init__(self, payment, *answers):
        super().__init__(payment)
        self.answers = list(answers)

    def execute(self):
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture
def invoker():
    return RetryInvoker(DELAYS)


def test_first_try_is_one_minute_after_the_timeout(invoker):
    assert invoker.first_at(START) == START + timedelta(minutes=1)


def test_no_answer_tries_again_after_5_and_15_minutes_then_is_used_up(invoker):
    payment = Unknown()
    command = Answer(payment, None, None, None)
    for expected in (5, 15):
        attempt = invoker.run(command)
        assert attempt.answer is None
        assert attempt.next_at == START + timedelta(minutes=expected)
        payment.next_retry_at = attempt.next_at
    last = invoker.run(command)
    assert last.used_up
    assert payment.retry_count == 3


@pytest.mark.parametrize("answer", [True, False])
def test_an_answer_ends_the_retries(invoker, answer):
    attempt = invoker.run(Answer(Unknown(), answer))
    assert attempt.answer is answer
    assert attempt.next_at is None
    assert not attempt.used_up


def test_a_crashing_command_counts_as_no_answer_and_is_retried(invoker):
    payment = Unknown()
    attempt = invoker.run(Answer(payment, ConnectionError("reset")))
    assert attempt.answer is None
    assert attempt.next_at == START + timedelta(minutes=5)
    assert payment.retry_count == 1


def test_query_biller_asks_the_gateway_about_the_payment():
    asked = []

    class Gateway:
        def query(self, service, payment):
            asked.append((service, payment.reference))
            return True

    payment = Unknown()
    command = QueryBiller(Gateway(), lambda service_id: f"service:{service_id}", payment)
    assert command.execute() is True
    assert asked == [("service:electricity", "PL-1")]
