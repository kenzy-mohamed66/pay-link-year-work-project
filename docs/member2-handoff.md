# Payment Processing and Biller Catalog: where things stand

## Done and tested
- State pattern, idempotency (hard case 1), timeout and Unknown (hard case 2),
  re-query after 1, 5 and 15 minutes, biller catalog.
- Migrations for catalog and payment tables.

## Written but not run
- API routes (12 endpoints) and `tests/test_api.py`. CI is their first run.

## Still to do (Member 2)
- Database versions of `InMemoryPayments` and `CatalogService`. Until then data is
  lost on restart. Keep `add()` atomic and `lock()` as `SELECT ... FOR UPDATE`, and
  update the wallet in the same transaction as the payment status.
- A sweep for payments left in SENT_TO_BILLER (crash, or a callback that never comes).
- Replace the header based login in `app/auth.py` with Member 1's.

## What the others plug in (`app/payments/ports.py`, `app/wiring.py`)
- Member 1: `Wallet.hold/capture/release` (safe to repeat; capture also books fee and
  commission) and `FraudRule` chain as `check(payment) -> reason or None`.
- Member 3: `BillerGateway`. Raise `BillerRefused` only when the biller definitely did
  not take the money. Return None from `pay` for TopUpNet. The callback route calls
  `payments.resolve(id, paid=...)`; repeats are ignored, and a conflicting answer raises
  `InvalidTransition`, which you should log and flag (US-24).
- Member 4: `Fees.fee_for`, `Events.publish`. Reconciliation calls `resolve` too.
## Crash recovery
On startup, `app/main.py` calls `PaymentService.recover_stranded()`. Any payment
still in SENT_TO_BILLER is moved to UNKNOWN through the normal `time_out` event,
its money stays held, and it is re-queried by the usual retry rules (1, 5 and 15
minutes). It is never refunded automatically. Both repositories provide
`sent_without_answer()` for this.