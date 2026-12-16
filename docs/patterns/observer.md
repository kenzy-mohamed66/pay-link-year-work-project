# Pattern note: Observer (payment notifications)

Folders: `app/events.py`, `app/notifications/service.py`, `app/wiring.py`,
tests in `tests/notifications/test_events.py` and
`tests/notifications/test_notifications.py`.

## Problem
When a payment is completed or fails, the customer must get an SMS and a push
message (FR-22). Payment Processing must not depend on Notifications, and a
notification outage must never block or undo a payment (hard case 5, ADR 2).
Later, Reconciliation also needs to hear the same events.

## Roles
| Observer role | PayLink class |
|---|---|
| Subject | `EventBus` (`subscribe`, `unsubscribe`, `publish`) |
| Observer interface | `Observer` protocol: `update(name, payment)` |
| Concrete observer | `ChannelNotifier`, one per channel (SMS, PUSH) |
| Publisher of events | `PaymentService._publish` through the `Events` port |
| Wiring | `notifications.attach(events)` in `app/wiring.py` |

```
PaymentService --publish--> EventBus --update--> ChannelNotifier(SMS)  --> NotificationService.notify
                                     \--update--> ChannelNotifier(PUSH) --> NotificationService.notify
```

## Code before
Commit `3c2e97b`: observers were plain functions, and one function did every
channel in a loop.

```python
class EventBus:
    def subscribe(self, name, observer):
        """observer is a function (name, payment)."""
        self._observers[name].append(observer)

# NotificationService
def on_payment_event(self, name, payment):
    ...
    for channel in self.providers:
        notification = Notification(payment.customer_id, payment.id, channel, name, message)
        self.store.add(notification)
        self._attempt(notification)

# wiring.py
events.subscribe("payment.completed", notifications.on_payment_event)
events.subscribe("payment.failed", notifications.on_payment_event)
```

Weaknesses:
- No observer interface: any callable was accepted and only failed when an
  event arrived.
- No way to unsubscribe.
- Event names were bare strings. `subscribe("payment.complted", ...)` was
  accepted and the observer never heard anything.
- One error in the SMS part of the loop (for example the database refusing the
  row) stopped the push message for the same payment.

## AI prompt and answer
Tool: Claude (Opus 5.5). Date: 2026-12-16.

**Prompt**

> read the project and understand the structure then build the observer design
> pattern for notifications

**Answer (summary)**
- `app/events.py`: event-name constants (`PAYMENT_COMPLETED`, `PAYMENT_FAILED`),
  an `Observer` protocol with `update(name, payment)`, and `EventBus` as the
  subject. `subscribe` refuses unknown event names and objects without `update`,
  ignores a duplicate subscription, and `unsubscribe` was added. `publish` still
  catches each observer's error, so one broken observer does not silence the
  others, and works on a copy so an observer may unsubscribe while it is being
  told.
- `ChannelNotifier`: the concrete observer, one per channel.
  `NotificationService.attach(bus)` subscribes one per provider to every event
  that has a template and returns them; `detach` removes them.
  `on_payment_event` became `notify(channel, name, payment)`. Retry, storage and
  audit did not change.
- Tests were written first and failed (red), then passed (green). They cover
  unsubscribe, duplicate and misspelt subscriptions, channel isolation, detach,
  and adding a channel with a new provider only. Hard cases 3 and 5 still pass.

Drawbacks it listed:
- One more class and one more level of indirection than calling the service
  directly.
- The message is now formatted once per channel instead of once per event. The
  cost is negligible.
- Observers run in-process and one after the other, so a slow observer still
  delays the response. Retries run on a timer, which limits this.
- Events are still lost if the process stops between saving the payment and
  publishing (no outbox, see ADR 2).
- The payload is the mutable `Payment` object, so an observer could change it.

## Critique
I checked the design against the assignment, which asks to use the
Observer pattern for notifications. It matches: `EventBus` is the subject,
`Observer` is the interface and `ChannelNotifier` is the concrete observer.
Payment Processing only publishes events and does not know who listens.

The new version makes the work more organized and has fewer problems than the
first event bus:
- Each channel is its own observer, so an SMS problem no longer stops the push
  message.
- A misspelt event name, or an observer without `update`, is refused when it
  subscribes instead of failing silently later.
- Observers can now be removed with `unsubscribe` / `detach`.
- Adding a channel such as email only needs a new provider.

Fixed after the first answer:
- The first design made one observer per channel per event. I changed it to one
  observer per channel that listens to both events, which is simpler, and
  updated the test to match.
- `tests/notifications/test_postgres_notifications.py` still called the old
  `on_payment_event` method. It is skipped locally without a database, so the
  full test run did not catch it. I changed it to use `attach(bus)`. CI runs it
  against PostgreSQL.

Verdict: accepted with these fixes. All tests pass (267 passed, 5 skipped locally because they need PostgreSQL).

## Later: the same observers behind RabbitMQ
When the events moved onto RabbitMQ (ADR 2), the observers did not change. In
each worker (`app/worker.py`) RabbitMQ feeds a local `EventBus`, which tells the
same `ChannelNotifier` observers, and a new `PaymentRecorder` observer for
Reconciliation. Two changes were needed:
- Observers now receive a `PaymentEvent` (a JSON-safe snapshot) instead of the
  `Payment` object, which also removes the drawback that an observer could
  change the payment.
- `publish` returns how many observers failed, so the worker can ask RabbitMQ
  for the message again.

## Final code
See `app/events.py`, `app/notifications/service.py`, `app/reconciliation/service.py`,
`app/worker.py` and `app/wiring.py`.
