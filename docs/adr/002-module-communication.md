# ADR 2: How modules communicate

Status: proposed (team to confirm). Owner: Member 2.

## Context
A payment needs an immediate answer from fraud checks, wallet and biller. A receipt
or a reconciliation does not, and its failure must not fail the payment (hard case 5).

## Options
| | Direct calls only | Events only | Calls for money, events for the rest |
|---|---|---|---|
| Answer to the customer | Immediate | Needs polling | Immediate |
| SMS outage affects payments | Yes, unless handled everywhere | No | No |
| Following one payment | Easy | Hard | Easy up to completion |
| Extra infrastructure | None | Broker | Broker, in Phase 2 evolution |

## Decision
Synchronous calls through ports for wallet, fraud, fees and billers. Events
(`payment.completed`, `payment.failed`) for Notifications and Reconciliation,
published in process first and through a broker afterwards.

## Consequences
- Publishing failures are caught, so a payment is never undone by a notification.
- An event can be lost if the process stops between saving the payment and
  publishing. A transactional outbox would close this gap; it is not built yet.
