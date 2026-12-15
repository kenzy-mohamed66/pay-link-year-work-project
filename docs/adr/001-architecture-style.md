# ADR 1: Architecture style

Status: proposed (team to confirm). Owner: Member 2.

## Context
Four students, one deadline, money that must stay consistent. The brief asks for a
layered or hexagonal modular monolith first, then Notifications and Reconciliation
moved to an event-driven or service-based style. Billers differ and will change.

## Options
| | Hexagonal modular monolith | Layered monolith | Microservices |
|---|---|---|---|
| Money consistency | One database transaction | One database transaction | Sagas across services |
| Changing a biller | New adapter behind a port | Business layer tends to depend on the client code | Redeploy one service |
| Testing without other modules | Fakes plug into ports | Harder: layers call concrete classes | Needs contract tests |
| Operating effort | Low | Low | High |
| Independent scaling | No | No | Yes |

## Decision
Hexagonal modular monolith. Each module exposes a public interface; Payment
Processing depends only on the ports in `app/payments/ports.py`. Notifications and
Reconciliation later move behind a message broker.

## Consequences
- Good: simple deployment; ElectroCo v2 stays inside one adapter.
- Cost: the whole application scales and fails as one unit.
- Cost: nothing enforces module boundaries; reviewers must watch the imports.
