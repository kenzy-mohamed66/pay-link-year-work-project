# Pattern note: Command (biller retries)

Files: `app/payments/retries.py` (new), `app/payments/service.py` (`_requery`),
tests in `tests/payments/test_retries.py`.

## Problem
An Unknown payment must be re-queried after 1, 5 and 15 minutes, then wait for
reconciliation (FR-13, US-21). `_requery` in `PaymentService` mixed three jobs in
one method: what to ask the biller, how to survive a crash of that call, and the
retry rules (count the attempt, work out the next time, decide the retries are used
up). Changing the retry rules, or retrying a different call, meant editing the
payment service.

## Code before
Commit `a17a645`, `PaymentService._requery`:

```python
def _requery(self, payment):
    try:
        service = self._service(payment.service_id, include_disabled=True)
        paid = self.gateway.query(service, payment)
    except Exception:
        log.warning("re-query failed for %s", payment.reference, exc_info=True)
        paid = None
    payment.retry_count += 1
    if paid is not None:
        self.resolve(payment.id, paid=paid, reason="answer to re-query",
                     biller_reference=payment.biller_reference)
        return
    done = payment.retry_count
    if done < len(self.retry_delays):
        gap = self.retry_delays[done] - self.retry_delays[done - 1]
        payment.next_retry_at += gap
    else:
        payment.next_retry_at = None
        payment.awaiting_reconciliation = True
        ...
```

## AI refactoring prompt and answer
Tool: Claude. Date: 2026-12-17.

**Prompt**

> Context: PaymentService._requery in app/payments/service.py re-queries Unknown
> payments after 1, 5 and 15 minutes; the retry rules and the biller call are mixed
> in one method.
> Task: refactor the retries to the Command pattern.
> Constraints: the retry times and the existing tests must not change; the schedule
> stays in the database (next_retry_at), so retries survive a restart; payments
> still only know billers through the BillerGateway port.

**Answer (summary)**
- `RetryCommand`, the command: one biller call with `execute()`, returning True
  (paid), False (not paid) or None (no answer).
- `QueryBiller`, the concrete command: finds the service and calls
  `gateway.query`.
- `RetryInvoker`, the invoker: runs any command and owns the rules. It counts the
  attempt, turns a crash into "no answer", and returns an `Attempt` with the next
  time, or `used_up` when the 3 tries are spent.
- `PaymentService`, the client: builds the command, hands it to the invoker and
  acts on the `Attempt` (resolve, schedule the next try, or wait for
  reconciliation).

All 321 existing tests passed unchanged, including the 1, 5 and 15 minute test in
`tests/payments/test_unknown.py`. Six new tests cover the command and the invoker
on their own.

## Critique
- Better: the retry rules are in one small class that can be tested without a
  payment service, a wallet or a biller (`tests/payments/test_retries.py`).
  `_requery` now only says what to do with the answer.
- Better: a new kind of retry, such as re-sending a request a biller never
  acknowledged, is a new command class. The invoker does not change.
- Limit: the classic Command keeps a queue of command objects. Here the queue is
  the database (`next_retry_at`), because retries must survive a restart. So a
  command is rebuilt from the payment each time it is due, not stored. The pattern
  shapes the code, not the storage.
- Limit: with only one command today (`QueryBiller`), it is more code than the
  old method. It pays off only if a second retried call appears.

## Final code
See `app/payments/retries.py` and `PaymentService._requery` in
`app/payments/service.py`.
