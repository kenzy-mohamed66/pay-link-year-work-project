# Load test: 100 payments per second for 1 minute (NFR-2)

Script: [`scripts/load_test.py`](../../scripts/load_test.py). Each run writes a
`run-<date>-<time>.json` (all figures) and a `.md` (the same as a table) to this folder.

## How to run it

Start PayLink, then run the script from the project folder:

```
docker compose up --build          # or, without Docker: uvicorn app.main:app
python scripts/load_test.py        # 100 payments/s for 60 s on http://localhost:8000
```

Options: `--rate`, `--duration`, `--base-url`, `--label` (describes the stack in the
report). It logs in as the demo admin; set `ADMIN_PHONE` and `ADMIN_PASSWORD` if the
stack uses other values. It needs only `httpx`, which is in `requirements-dev.txt`.
The exit code is 0 when the test passed.

## What it does

1. **Setup.** Makes sure ElectroCo, AquaCo and TopUpNet each have a service (it reuses
   them on a second run), then registers 1,500 customers and tops up each wallet with
   1,000 EGP. A customer may make only 5 payments a minute (fraud velocity rule), so
   the 6,000 payments are spread over 1,500 customers, 4 each, instead of turning the
   rule off. Each payment is 50 EGP, well under the daily limit.
2. **Load.** Sends `POST /payments` at a fixed 100 per second for 60 s, rotating
   between the three billers, each with its own `Idempotency-Key`. Requests are sent
   on schedule whether or not earlier ones have answered (an open loop), so a slow
   server cannot quietly lower the load.
3. **Pass rule.** All 6,000 requests were sent at 100/s (±2%) and every one returned
   201 with `COMPLETED` (ElectroCo, AquaCo) or `SENT_TO_BILLER` (TopUpNet, which
   answers later by callback).

## Result: 17 December 2026 (in-memory stack)

Full figures: [`run-20261217-230556.md`](run-20261217-230556.md).

**Passed.** All 6,000 payments were accepted. None were rejected, failed or left Unknown.

| Measure | Value |
|---|---|
| Sent | 6,000 in 59.99 s (100.01 per second) |
| Accepted | 6,000 (100%): 4,000 COMPLETED, 2,000 SENT_TO_BILLER |
| HTTP errors / timeouts | 0 / 0 |
| Latency p50 / p95 / p99 / max | 28 ms / 2.8 s / 5.4 s / 6.5 s |
| Last answer | 64.8 s after the first request |

| Biller | Accepted | p50 | p95 | p99 |
|---|---|---|---|---|
| ElectroCo | 2,000 / 2,000 | 29 ms | 2.8 s | 5.4 s |
| AquaCo | 2,000 / 2,000 | 30 ms | 2.7 s | 5.2 s |
| TopUpNet | 2,000 / 2,000 | 26 ms | 2.8 s | 5.5 s |

**Stack used:** one `uvicorn app.main:app` process with no `DATABASE_URL` and no
`RABBITMQ_URL`, so the in-memory stores and the in-process event bus. The client ran
on the same Windows 11 laptop. Docker was not available on that machine, so this
run does not include PostgreSQL or RabbitMQ.

### What the figures show

- **The rate holds, but the server slows as data piles up.** For the first ~30 s
  every payment was answered within milliseconds (3,000 sent, 2,999 answered). After
  that, answers fell behind: about 100 waiting at 40 s, 120 at 50 s. Latency and
  throughput are therefore much better at the start of the minute than at the end.
- **Cause: the in-memory stores scan everything on every payment.** `WalletService`
  in `app/wallet/service.py` adds up a balance (`_balance`) and checks holds (`_has`)
  by scanning the whole ledger under one lock. `InMemoryPayments.relay_events` in
  `app/payments/repository.py` scans the whole outbox each time. Every payment adds
  ledger entries and events, so each payment costs a little more than the one before.
  The billers are not the bottleneck: the three mocks answer at once, and the latency
  is the same for all three.
- **The adapters are not the bottleneck either.** The biller latency figures are almost
  equal, and `TimeoutGateway` never reached its 10 s limit (no payment became Unknown).

### Limits of this run and the next step

- The mock billers answer immediately. Real AquaCo takes 2 to 4 s (see
  `docs/quality-analysis.md`), which this test does not simulate.
- The PostgreSQL stack replaces the scans with indexed queries, but opens a new
  connection for each operation (no pool), so its figures will be different. Run the
  same command against `docker compose up` and add that run to this folder:

  ```
  python scripts/load_test.py --label "docker compose: PostgreSQL, RabbitMQ, 1 app container"
  ```
