# PayLink

A bill-payment and wallet backend. Customers top up a digital wallet and pay utility
bills (electricity, water, mobile, internet) from it. Year Work Project, CS251.

## Run it: two commands

You only need [Docker](https://docs.docker.com/get-docker/) (Docker Desktop on Windows
and macOS).

```
git clone https://github.com/mariamwaleeed/pay-link-year-work-project.git && cd pay-link-year-work-project
docker compose up --build
```

The first start takes a few minutes because Docker downloads the images. It's ready
when the log shows `Uvicorn running on http://0.0.0.0:8000`. Then open:

| What | Where |
|---|---|
| API with a page to try every endpoint (Swagger) | http://localhost:8000/docs |
| Health check | http://localhost:8000/health |
| RabbitMQ web UI (user `paylink`, password `paylink_dev`) | http://localhost:15672 |

Stop with `Ctrl+C`. `docker compose down` removes the containers. The data stays in Docker volumes; 
`docker compose down -v` deletes it as well.

If `docker compose up` says a port is already in use, something else on your computer
uses 8000, 5432, 5672 or 15672 (often a local PostgreSQL). Stop it and run the command
again.

### What starts

| Service | Job |
|---|---|
| `db` | PostgreSQL 16, the database |
| `migrate` | Creates or updates the tables from `migrations/`, then stops |
| `rabbitmq` | Message broker for payment events |
| `app` | The PayLink API (FastAPI) on port 8000 |
| `notifications-worker` | Reads payment events from RabbitMQ and sends the SMS and push messages |
| `reconciliation-worker` | Reads payment events from RabbitMQ and keeps Reconciliation's own copy of the payments |

The app and the workers start only after `migrate` has finished, so the tables always
exist.

### Demo admin

A demo admin is created on the first start:

- phone `01000000000`
- password `paylink-admin-1`

To use other values, set `ADMIN_PHONE` and `ADMIN_PASSWORD` before `docker compose up`. 
Set `AUTH_SECRET` too, so login tokens keep working after a restart. 
Change all three before any real use.

## Try a payment

Everything below can be done at http://localhost:8000/docs. Endpoints that need a login have an `authorization` field: 
put `Bearer <token>` in it, using the token that `POST /auth/login` returned.

1. **Log in as the admin:** `POST /auth/login` with
   `{"phone": "01000000000", "password": "paylink-admin-1"}`.
2. **Add a biller and a service** (admin token):
   - `POST /admin/billers` with `{"code": "ELECTROCO", "name": "ElectroCo", "protocol": "REST"}`
   - `POST /admin/billers/{biller_id}/services` with
     `{"name": "Electricity bill", "min_amount": "5.00", "max_amount": "10000.00", "input_fields": ["meter_number"]}`
3. **Register a customer and log in:**
   - `POST /accounts` with
     `{"full_name": "Test Customer", "phone": "01012345678", "password": "customer-pass-1"}`
   - then `POST /auth/login` with that phone and password.
4. **Top up the wallet** (customer token): `POST /wallet/top-ups` with
   `{"amount": "1000.00", "card_number": "4111111111111111"}`.
5. **Look up the bill:** `POST /bills/inquiry` with
   `{"service_id": "<service id>", "fields": {"meter_number": "123"}}`. It shows the
   amount, the fee and the total.
6. **Pay it** (customer token): `POST /payments` with the same body plus
   `"amount": "350.00"` and an `Idempotency-Key` header such as `pay-1`. Sending the
   same request again with the same key returns the same payment, so the bill is
   never paid twice.
7. **See the result:**
   - `GET /wallet` shows the new balance.
   - `GET /notifications` shows the SMS and the push message. The notifications worker
     sent them through RabbitMQ, so they appear a moment after the payment.

`scripts/smoke.py` runs these same steps automatically. The pipeline runs it on every
push.

## Run the tests

For development without Docker, use Python 3.12 or newer:

```
python -m venv .venv
.venv/Scripts/activate        # Windows; on Linux or macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
pytest
ruff check app tests
```

Without a database the tests use in-memory stores, and they skip the PostgreSQL and RabbitMQ tests. 
To run those tests as well, start `docker compose up -d db rabbitmq`
and set:

```
TEST_DATABASE_URL=postgresql://paylink:paylink_dev@localhost:5432/paylink
TEST_RABBITMQ_URL=amqp://paylink:paylink_dev@localhost:5672/%2F
```

## How it is built

- **Style:** a hexagonal modular monolith ([ADR 1](docs/adr/001-architecture-style.md)).
  Each module in `app/` (accounts, catalog, wallet, payments, fees, fraud, refunds,
  notifications, reconciliation, integrations) has its own service, and payments talk
  to the other modules only through ports.
- **Events:** every payment saves its events in an outbox table, in the same
  transaction as the payment itself. The app then publishes them to RabbitMQ, and
  the two workers consume them. This means a payment never waits for an SMS, and an
  event can't be lost when the app crashes
  ([ADR 2](docs/adr/002-module-communication.md)).
- **Data:** each module owns its own tables
  ([ADR 3](docs/adr/003-data-ownership.md)).
- **Billers:** ElectroCo (REST, API v2), AquaCo (SOAP) and TopUpNet (asynchronous)
  are mock integrations behind one adapter, plus NetCo, a batch biller with no live
  bill inquiry that takes payments in a daily CSV file. A biller that does not answer
  within 10 seconds leaves the payment `UNKNOWN` with the money held; it is re-queried
  after 1, 5 and 15 minutes, then waits for reconciliation. TopUpNet payments stay
  `SENT_TO_BILLER` until its callback arrives. Real billers would need their real
  APIs and callback authentication.
- **Demo a slow biller:** start with `ELECTROCO_DELAY_SECONDS=12 docker compose up`.
  An ElectroCo payment then times out and becomes `UNKNOWN`, and the re-query about
  a minute later completes it.

### Design patterns

| Pattern | Where | Note |
|---|---|---|
| Adapter, Factory | Biller integrations (`app/integrations/`) | [adapter_pattern.md](docs/adapter_pattern.md) |
| Command | Biller retries (`app/payments/retries.py`) | [command.md](docs/patterns/command.md) |
| State | Payment lifecycle (`app/payments/`) | [state.md](docs/patterns/state.md) |
| Strategy | Fee rules: fixed, percentage, tiered (`app/fees/`) | [strategy.md](docs/patterns/strategy.md) |
| Chain of Responsibility | Fraud checks (`app/fraud/`) | [chain-of-responsibility.md](docs/patterns/chain-of-responsibility.md) |
| Observer | Notifications and reconciliation (`app/events.py`) | [observer.md](docs/patterns/observer.md) |

## Documentation

- [Requirements](docs/requirements.md)
- [Design diagrams](docs/design/) (use case, class, sequence, ER, state)
- [Architecture decisions](docs/adr/)
- [Quality analysis](docs/quality-analysis.md)
- [Load test](docs/load-test/README.md) (100 payments per second for 1 minute)
- [Biller change report](docs/biller-change-report.md) (files changed by ElectroCo v2
  and by adding NetCo)
- [Deployment and rollback](docs/deployment.md) and the
  [deployment comparison](docs/deployment-comparison.md)
- [Prompt log](docs/prompt-log.md)

## Pipeline

GitHub Actions (`.github/workflows/ci.yml`) runs on every push and pull request:

1. Lint and run the tests against real PostgreSQL and RabbitMQ.
2. Deploy the whole stack with `scripts/deploy.sh`, pay one bill with
   `scripts/smoke.py`, and test the rollback.
3. On `main`, when it is switched on, deploy to the team machine.

## Team

| Member | Name |
|---|---|
| Member 1 | Sondos Osama |
| Member 2 | Kenzy Mohamed |
| Member 3 | Mariam Waleed |
| Member 4 | Mariam Mohamed |

## Contribution rules

- `main` is protected: work in a branch and open a pull request.
- Another teammate reviews every pull request before it is merged.
- Name the AI tool in the commit message when AI wrote more than half of a change.
