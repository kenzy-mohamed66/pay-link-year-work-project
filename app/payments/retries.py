"""Command pattern for biller retries (FR-13, US-21).

A command is one call to a biller, packed as an object with execute(), so it
can be run now and run again later. The invoker runs any command and owns the
retry rules: count the attempt, treat a crash as "no answer", and work out
when to try again or that the retries are used up. The service that schedules
retries no longer needs to know how a retry works.
"""
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

log = logging.getLogger(__name__)


class RetryCommand(ABC):
    """One biller call that can be repeated."""

    def __init__(self, payment):
        self.payment = payment

    @abstractmethod
    def execute(self) -> bool | None:
        """True = paid, False = not paid, None = still no answer."""


class QueryBiller(RetryCommand):
    """Ask the biller what happened to an Unknown payment."""

    def __init__(self, gateway, find_service, payment):
        super().__init__(payment)
        self.gateway, self.find_service = gateway, find_service

    def execute(self):
        service = self.find_service(self.payment.service_id)
        return self.gateway.query(service, self.payment)


@dataclass(frozen=True)
class Attempt:
    answer: bool | None  # what the command returned
    next_at: datetime | None  # when to run it again, None if no more tries

    @property
    def used_up(self) -> bool:
        return self.answer is None and self.next_at is None


class RetryInvoker:
    """Runs a command once per due time: after 1, 5 and 15 minutes by default.

    `delays` are measured from when the payment became Unknown, so a late
    timer run does not push the later tries back.
    """

    def __init__(self, delays):
        self.delays = list(delays)

    def first_at(self, since: datetime) -> datetime:
        return since + self.delays[0]

    def run(self, command: RetryCommand) -> Attempt:
        payment = command.payment
        try:
            answer = command.execute()
        except Exception:
            log.warning("re-query failed for %s", payment.reference, exc_info=True)
            answer = None
        payment.retry_count += 1
        if answer is not None:
            return Attempt(answer, None)
        done = payment.retry_count
        if done < len(self.delays):
            gap = self.delays[done] - self.delays[done - 1]
            return Attempt(None, payment.next_retry_at + gap)
        return Attempt(None, None)
