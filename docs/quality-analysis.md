# Quality analysis: hexagonal modular monolith

Nothing here is load tested yet. Replace estimates with measured numbers.

## Performance (target: 100 payments per second for 1 minute)
Calls between modules are in process, so most of the time is spent waiting for the
biller and the database. Waiting requests add up: by Little's law, 100 requests per
second that each take 3 s (AquaCo takes 2 to 4 s) means about 300 in flight.
FastAPI runs ordinary `def` routes on a limited thread pool (40 threads by default),
so the current code would queue far below the target for slow billers.
Options before the load test: raise the pool limit, make the biller adapters async,
or return "processing" immediately and call the biller from a worker.

## Availability (target: one biller outage does not stop the others)
Every biller call has a 10 s limit and runs on its own thread, and a timeout leaves
the payment Unknown with the money held. This limits the damage but does not meet
the target alone: requests to a dead biller still occupy the shared request pool.
A per-biller concurrency limit or circuit breaker is needed. The application and the
database are each a single point of failure in the local deployment.

## Modifiability (target: a new biller touches only integration and configuration)
Payment Processing knows billers only through `BillerGateway` and the catalog entry,
so a new biller or ElectroCo v2 should change an adapter and configuration.
This must be shown with the list of changed files once Member 3's adapters exist.
The cost of the style is that one module cannot be deployed or scaled by itself.

## Trade-off
We accept weaker independent scaling and fault isolation in exchange for single
database transactions on money and much simpler operation for a team of four.
