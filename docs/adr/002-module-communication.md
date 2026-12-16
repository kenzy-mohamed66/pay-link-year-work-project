# ADR 2: How modules communicate

Status: accepted (team decision, 2026-12-16). Owner: Member 2; broker and
outbox: Member 4.

## Context
A payment needs an immediate answer from fraud checks, wallet and biller. A receipt
or a reconciliation does not, and its failure must not fail the payment (hard case 5).

## Options
| | Direct calls only | Events only | Calls for money, events for the rest |
|---|---|---|---|
| Answer to the customer | Immediate | Needs polling | Immediate |
| SMS outage affects payments | Yes, unless handled everywhere | No | No |
| Following one payment | Easy | Hard | Easy up to completion |
| Extra infrastructure | None | Broker | Broker |

## Decision
Synchronous calls through ports for wallet, fraud, fees and billers. Events for
Notifications and Reconciliation, sent through **RabbitMQ**.

| Event | When |
|---|---|
| `payment.completed` | the biller took the payment, the money is captured |
| `payment.failed` | the biller refused it, the money is returned |
| `payment.rejected` | stopped before the biller (fraud check, limits, funds) |
| `payment.unknown` | no answer from the biller yet |
| `payment.unresolved` | re-queries used up, waits for the settlement file |

```
PaymentService --save payment + event (one transaction)--> outbox_event
outbox relay ---------------------------------------------> RabbitMQ exchange paylink.events
   queue paylink.notifications  (completed, failed) --> notifications-worker
   queue paylink.reconciliation (all five)           --> reconciliation-worker
   a message that fails twice --> queue paylink.dead
```

- **Transactional outbox.** An event is saved in `outbox_event` in the same
  transaction as the payment change, then published and marked sent. The relay
  runs after each change and every 10 seconds.
- **Separate workers.** `python -m app.worker notifications|reconciliation` runs
  in its own container from the same image. The broker feeds a local
  `EventBus`, so the observers are the same as in process (Observer pattern).
- **Reconciliation keeps its own copy** of the payments (`reconciliation_payment`),
  filled from events, instead of reading the payment table (ADR 3). Resolving an
  Unknown payment still goes through `PaymentService`.
- **Message.** `PaymentEvent` as JSON: `event_id`, `name`, `version`, `payment_id`,
  `reference`, `customer_id`, `service_id`, `status`, `amount` and `fee` (as
  text, never floats), `failure_reason`, `biller_reference`,
  `awaiting_reconciliation`, `created_at`, `occurred_at`.
- Without `RABBITMQ_URL` (unit tests, local runs) the in-process `EventBus` is
  used and nothing else changes.

## Consequences
- A broker outage never blocks or undoes a payment: the event waits in the
  outbox and is sent when RabbitMQ is back. The gap of the first version (an
  event lost if the process stopped between saving and publishing) is closed.
- Delivery is **at least once**: an event can arrive twice (a crash after
  publishing but before marking it sent, or a redelivery). Consumers accept
  this: a notification is unique per payment, channel and event; the
  reconciliation copy only takes an event newer than the one it holds.
- Events can arrive out of order across relays; the copy uses `occurred_at`.
- Reconciliation's copy is **eventually consistent**: a payment appears in it a
  moment after the payment changes.
- A worker that is stopped loses nothing: durable queues keep the messages.
- A message that fails twice goes to `paylink.dead` and must be looked at by
  hand (RabbitMQ web UI on port 15672).
- More to run and monitor: one broker and two workers.
