# Pattern note: State (payment life cycle)

Folders: `app/payments/states.py`, `app/payments/model.py`,
tests in `tests/payments/test_states.py` and `tests/payments/test_recovery.py`.

## Problem
A payment has 8 states and 9 allowed transitions (brief 2.5). Everything else must
be refused, for example refunding a Completed or an Unknown payment.

## Code before
Commit `31c6b79`: every event method carried its own list of allowed states.

```python
    def _move(self, event, allowed_from, target, reason):
        if self.status not in allowed_from:
            raise InvalidTransition(f"cannot {event} a {self.status.value} payment")
        self.history.append(
            (self.status.value, target.value, reason, datetime.now(timezone.utc))
        )
        self.status = target

    def hold_funds(self, reason=""):
        self._move("hold_funds", [Status.INITIATED], Status.FUNDS_HELD, reason)

    # reject() and send() look the same
    def confirm(self, reason=""):
        allowed = [Status.SENT_TO_BILLER, Status.UNKNOWN]
        self._move("confirm", allowed, Status.COMPLETED, reason)

    def refuse(self, reason=""):
        allowed = [Status.SENT_TO_BILLER, Status.UNKNOWN]
        self._move("refuse", allowed, Status.FAILED, reason)

    def time_out(self, reason=""):
        self._move("time_out", [Status.SENT_TO_BILLER], Status.UNKNOWN, reason)

    def refund(self, reason=""):
        self._move("refund", [Status.FAILED], Status.REFUNDED, reason)
```

## AI refactoring prompt and answer
Tool: Claude. Date: 2026-12-12. Logged in `docs/prompt-log.md`.

**Prompt**

> Role: senior Python developer. Context: a payment life cycle with 8 states and
> 9 transitions; each event method currently checks its own list of allowed states.
> Task: refactor to the State pattern. Constraints: keep the public methods and the
> tests unchanged; an event not defined by a state must be refused. Output: code,
> then the drawbacks of your design.

**Answer (summary of the code)**

```python
class PaymentState:
    status: Status

    def _refused(self, event):
        raise InvalidTransition(f"cannot {event} a {self.status.value} payment")

    def hold_funds(self): self._refused("hold_funds")
    def reject(self): self._refused("reject")
    def send(self): self._refused("send")
    def confirm(self): self._refused("confirm")
    def refuse(self): self._refused("refuse")
    def time_out(self): self._refused("time_out")
    def refund(self): self._refused("refund")


class Initiated(PaymentState):
    status = Status.INITIATED
    def hold_funds(self): return Status.FUNDS_HELD
    def reject(self): return Status.REJECTED

class SentToBiller(PaymentState):
    status = Status.SENT_TO_BILLER
    def confirm(self): return Status.COMPLETED
    def refuse(self): return Status.FAILED
    def time_out(self): return Status.UNKNOWN

# FundsHeld, Unknown, Failed, Completed, Rejected, Refunded follow the same shape

STATES = {s.status: s() for s in (Initiated, FundsHeld, SentToBiller, Unknown,
                                  Failed, Completed, Rejected, Refunded)}
```

```python
# in Payment
def _apply(self, event, reason):
    target = getattr(STATES[self.status], event)()
    self.history.append(
        (self.status.value, target.value, reason, datetime.now(timezone.utc))
    )
    self.status = target

def hold_funds(self, reason=""): self._apply("hold_funds", reason)
def confirm(self, reason=""): self._apply("confirm", reason)
# the other public methods are one line each
```

The AI listed these drawbacks: more classes than a transition table; states only
pick the next status and hold no behaviour; dispatching with `getattr` hides the
event names from the type checker; `Status` and the state classes carry the same
information twice; history entries are plain tuples.

**Verdict:** Accepted with changes. I kept the AI's structure (a base state that
refuses every event, one class per state) but wrote `Unknown` with only
`confirm` and `refuse`, so refunding an Unknown payment is impossible by
construction, and I kept wallet, retry and audit logic in `PaymentService`.
I checked the result with the existing tests, which pass unchanged.

## Critique
I kept the State pattern even though a dictionary of (state, event) -> next state
would be shorter. Each state class only returns the next status, so honestly the
classes do not do much yet. I kept them for two reasons. The base class refuses
every event by default, so a new event is closed until I open it in a state. And
Unknown has no refund method at all, so the rule "an Unknown payment is never
refunded automatically" is part of the structure, not an if statement somebody can
forget.

I left the side effects (wallet, retries, audit, events) in `PaymentService`, so
the states stay simple and easy to test. The downside is that the service has to
protect the order of steps itself. For example, `resolve()` must also handle a
payment that is already Failed, to finish a release that was interrupted.

Two things I would improve with more time. History is a list of tuples that
`service.py` and the Postgres repository read by position, so a small dataclass
would be safer. And `Status` and the state classes repeat the same information.
When I added crash recovery, it reused the existing `time_out` event, so the
pattern needed no new transition. That showed the structure is easy to extend.

## Final code
See `app/payments/states.py`.