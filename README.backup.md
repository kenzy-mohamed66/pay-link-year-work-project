# PayLink

A bill-payment and wallet backend: customers pay utility bills (electricity, water, mobile, internet) from a digital wallet. Year Work Project, CS251.

## Status

Phase 1: requirements, design and DevOps foundation.

## Tech stack

To be decided and declared in Phase 1 (language, framework, relational database, Docker, GitHub Actions).

## How to run

    git clone https://github.com/kenzy-mohamed66/pay-link-year-work-project.git
    cd pay-link-year-work-project
    docker compose up

## Documentation

- [Requirements](docs/requirements.md)
- [Design diagrams](docs/design/)
- [Prompt log](docs/prompt-log.md)

## Team

| Member | Name | Phase 1 work |
|---|---|---|
| Member 1  |  Mariam waleed | Problem summary, stakeholders, user stories FR-1 to FR-7, use-case diagram, repo setup, PDF and `phase-1` tag |
| Member 2 | Mariam mohamed  | User stories FR-8 to FR-14, non-functional requirements, domain class diagram, GitHub Actions workflow |
| Member 3 | Kenzy | User stories FR-15 to FR-21, ambiguities and AI questions list, sequence diagrams (pay a bill, refund a failed payment) |
| Member 4 | Sondos | User stories FR-22 to FR-28, ER diagram, payment state diagram, Dockerfile and docker compose |



## Contribution rules

- `main` is protected: work in a branch and open a pull request.
- Another teammate reviews every pull request before merge.
- Name the AI tool in the commit message when AI wrote more than half of a change.

## Phase 2 – (Mariam waleed): Biller Integration and Payment Reliability

### Biller Integrations
Implemented integrations for:
- **ElectroCo:** Electricity bill payment integration.
- **AquaCo:** Water bill payment integration.
- **TopUpNet:** Mobile top-up integration with asynchronous payment handling.

### Design Patterns
- **Adapter Pattern:** `BillerGatewayAdapter` connects the payment system to different biller integrations through a common interface.
- **Factory Pattern:** `BillerIntegrationFactory` creates the required biller integration based on its name.

### Payment Reliability
- **Timeout Handling:** Prevents slow biller responses from blocking payment processing indefinitely.
- **Retry Mechanism:** Retries unknown payment outcomes using scheduled delays.
- **Recovery:** Recovers payments left in an intermediate state after application restart.
- **Callback Handling:** Processes asynchronous TopUpNet payment results.
- **Duplicate Callback Protection:** Prevents the same callback from settling a payment more than once.

### Testing
The implementation was tested as part of the project test suite.

Latest full test result: **194 passed, 2 skipped**.

### Important Notes
- TopUpNet payments initially remain in `PENDING` until a callback is received.
- Unknown payment outcomes keep the wallet amount held until the payment is resolved.
- The current biller integrations use mock responses and require real provider APIs and callback authentication before production deployment.