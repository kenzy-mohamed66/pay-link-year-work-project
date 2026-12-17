# Quality analysis: hexagonal modular monolith

These figures are estimates from the design and the code. A load test (100 payments
per second for 1 minute against the mock billers) is planned for the final week, and
the measured numbers will replace the estimates here.

## Performance (target: 100 payments per second for 1 minute)
**Measured (17 December 2026, in-memory stack):** the target was met: 6,000 of 6,000
payments accepted at 100 per second, p50 28 ms, p95 2.8 s, p99 5.4 s. Latency rose in
the second half of the minute because the in-memory wallet and outbox scan all their
data on every payment. The PostgreSQL stack still has to be measured. Details:
[`load-test/README.md`](load-test/README.md).

Calls between modules are in process, so most of the time is spent waiting for the
biller and the database. Waiting requests add up: by Little's law, 100 requests per
second that each take 3 s (AquaCo takes 2 to 4 s) means about 300 in flight.
FastAPI runs ordinary `def` routes on a limited thread pool (40 threads by default),
so the current code would queue far below the target for slow billers.
The PostgreSQL repository and catalog open a new connection for each operation, with
no connection pool. At 100 payments per second this adds connection setup time to
every call and can reach the database's connection limit.
Options before the load test: use a connection pool, raise the thread pool limit,
make the biller adapters async, or return "processing" immediately and call the
biller from a worker.

## Availability (target: one biller outage does not stop the others)
Every biller call has a 10 s limit (`TimeoutGateway`), and a timeout leaves the
payment Unknown with the money held. After a restart, payments left in
SENT_TO_BILLER are moved to Unknown in the same way, so no payment is lost or
refunded by mistake. This limits the damage but does not meet the target alone:
requests to a dead biller still occupy the shared request pool. A per-biller
concurrency limit or a circuit breaker is needed.
Notifications and Reconciliation are consumed through RabbitMQ by their own worker
containers (ADR 2). A broker outage does not stop payments: each event is saved in
an outbox in the payment's transaction and sent when the broker is back, and a
stopped worker loses nothing because the queues are durable (hard case 5).
The application and the database are each a single point of failure in the local
deployment; the pipeline adds a health check and a documented rollback step.

## Modifiability (target: a new biller touches only integration and configuration)
Payment Processing knows billers only through `BillerGateway` and the catalog entry,
so a new biller or ElectroCo v2 should change an adapter and configuration.
This must be shown with the list of changed files once Member 3's adapters exist.
Fees, fraud checks, the wallet and events are also behind interfaces in `ports.py`,
and `app/wiring.py` is the only place that chooses an implementation, so replacing a
stand-in with the real module is a one-line change.
The cost of the style is that one module cannot be deployed or scaled by itself.

## Trade-off
We accept weaker independent scaling and fault isolation in exchange for single
database transactions on money and much simpler operation for a team of four.