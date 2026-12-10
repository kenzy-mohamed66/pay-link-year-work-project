# Pattern note: State (payment life cycle)

Folders: `app/payments/states.py`, `app/payments/model.py`,
tests in `tests/payments/test_states.py`.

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
TO DO (owner): run this prompt yourself, paste the real answer, and log it.

> Role: senior Python developer. Context: a payment life cycle with 8 states and
> 9 transitions; each event method currently checks its own list of allowed states.
> Task: refactor to the State pattern. Constraints: keep the public methods and the
> tests unchanged; an event not defined by a state must be refused. Output: code,
> then the drawbacks of your design.

## Critique
TO DO (owner): write your own. Points worth checking:
- A dictionary of (state, event) -> next state would be shorter than eight classes.
  The classes earn their place only if states gain behaviour of their own.
- State classes only choose the next status; side effects (wallet, retries) stay in
  `PaymentService`. Is that the right split?
- History entries are plain tuples; a small dataclass would be clearer.

## Final code
See `app/payments/states.py`.
