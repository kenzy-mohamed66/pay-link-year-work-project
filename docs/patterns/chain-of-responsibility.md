# Pattern note: Chain of Responsibility (fraud checks)

Folders: `app/fraud/rules.py`, tests in `tests/fraud/test_rules.py`.

## Problem
A payment must pass three checks in order: blocked account, velocity and daily
limit (FR-18, FR-19). New rules should be easy to add without editing the others.

## History
The first version (commit `3f6e387`) was written directly as a chain with AI help.
To compare the designs, it was flattened into one method (commit `600d7ed`) and
then refactored again with AI (commit `fae8028`).

## Code before
Commit `600d7ed`:

```python
def check(self, payment) -> str | None:
    user, now = payment.customer_id, payment.created_at
    if self.accounts.is_blocked(user, now):
        return "account blocked"

    others = [p for p in self.history(user) if p.id != payment.id]
    start = now - timedelta(seconds=60)
    if len([p for p in others if start < p.created_at <= now]) >= 5:
        self.accounts.block(user, now + timedelta(minutes=10))
        return "too many payments, account blocked for 10 minutes"

    limit = Decimal("30000" if self.accounts.is_verified(user) else "5000")
    today = sum(
        (p.amount for p in others
         if p.status not in NOT_SPENT and p.created_at.date() == now.date()),
        Decimal("0"),
    )
    if today + payment.amount > limit:
        return f"daily limit of {limit} EGP exceeded"
    return None
```

## AI refactoring prompt and answer
Tool: ChatGPT. Date: 2026-12-13.

**Prompt**

> Role: senior Python developer. Context: fraud checks for a wallet payment
> (blocked account, velocity, daily limit) are in one method. Task: refactor to
> Chain of Responsibility. Constraints: keep
> `FraudChain(accounts, history).check(payment)` and the tests unchanged; keep the
> rule order. Output: the code, then the drawbacks of your design.

**Answer (summary)**
A `FraudHandler` base class with `set_next` and `handle`, three handlers
(`BlockedAccountHandler`, `VelocityHandler`, `DailyLimitHandler`) and a
`FraudChain` that links them. Drawbacks it listed: more classes, harder
debugging, extra method calls, execution order set at linking time, repeated
history reads, and chain setup that changes when rules change.

The code in the first answer was incomplete as I received it, so I asked for the
whole file.

## Critique
Verdict: accepted. The tests passed unchanged.

- The first answer imported `Callable` without using it, which would fail `ruff`.
- History is now read twice (velocity and daily limit); the single method read it
  once. With a database this costs an extra query.
- A new handler that forgets `super().handle(payment)` silently skips all later
  rules.
- The extra method calls it mentioned do not matter next to a database read.
- The limits are still hard-coded; they should move to configuration.

## Final code
See `app/fraud/rules.py`.
