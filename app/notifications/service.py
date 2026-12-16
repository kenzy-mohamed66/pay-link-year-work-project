"""Notifications (FR-22, FR-23): SMS and push messages with retry."""
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from app.events import PAYMENT_COMPLETED, PAYMENT_FAILED

log = logging.getLogger(__name__)

TEMPLATES = {
    PAYMENT_COMPLETED: (
        "PayLink: your payment {reference} of {amount} EGP (fee {fee} EGP) "
        "was completed."
    ),
    PAYMENT_FAILED: (
        "PayLink: your payment {reference} of {amount} EGP failed: {reason}. "
        "Your money was returned to your wallet."
    ),
}


@dataclass
class Notification:
    user_id: str
    payment_id: str | None
    channel: str  # SMS, EMAIL or PUSH
    template_code: str
    message: str
    status: str = "PENDING"  # PENDING, SENT or UNDELIVERED
    attempts: int = 0
    last_attempt_at: datetime | None = None
    next_attempt_at: datetime | None = None
    id: str = field(default_factory=lambda: str(uuid4()))


class MemoryNotifications:
    def __init__(self):
        self._items = []

    def add(self, notification) -> bool:
        """False if this payment already has this message on this channel."""
        if notification.payment_id and any(
            (n.payment_id, n.channel, n.template_code)
            == (notification.payment_id, notification.channel, notification.template_code)
            for n in self._items
        ):
            return False
        self._items.append(notification)
        return True

    def save(self, notification):
        pass  # the object is already the stored one

    def due(self, now):
        return [
            n for n in self._items
            if n.status == "PENDING" and n.next_attempt_at and n.next_attempt_at <= now
        ]

    def for_payment(self, payment_id):
        return [n for n in self._items if n.payment_id == payment_id]

    def for_user(self, user_id):
        return [n for n in reversed(self._items) if n.user_id == user_id]


def utc_now():
    return datetime.now(timezone.utc)


class ChannelNotifier:
    """Concrete observer: sends one channel's message (SMS, PUSH...) for a
    payment event. Each channel is its own observer, so the event bus keeps a
    failure in one channel from stopping the others."""

    def __init__(self, service, channel):
        self.service, self.channel = service, channel

    def update(self, name, event):
        self.service.notify(self.channel, name, event)

    def __repr__(self):
        return f"ChannelNotifier({self.channel})"


class NotificationService:
    """Builds, stores and delivers notifications. providers maps a channel to an
    object with send(user_id, message), which raises when the provider is down.

    attach(bus) subscribes one ChannelNotifier per provider to every event that
    has a template; a new channel needs only a new provider.

    A failed message is tried again after each gap in retry_minutes (3 retries),
    then marked UNDELIVERED. Retries run from run_due(), on a timer, so a slow or
    dead provider never holds up a payment.
    """

    def __init__(self, store, providers, audit, retry_minutes=(1, 5, 15), now=utc_now):
        self.store, self.providers, self.audit, self.now = store, providers, audit, now
        self.gaps = [timedelta(minutes=m) for m in retry_minutes]

    def attach(self, bus):
        """Subscribe one observer per channel. Returns them, for detach()."""
        notifiers = [ChannelNotifier(self, channel) for channel in self.providers]
        for notifier in notifiers:
            for name in TEMPLATES:
                bus.subscribe(name, notifier)
        return notifiers

    def detach(self, bus, notifiers):
        for notifier in notifiers:
            for name in TEMPLATES:
                bus.unsubscribe(name, notifier)

    def notify(self, channel, name, event):
        """Create and send the message for one channel; ignores other events.

        A broker may deliver the same event twice: the store keeps one message
        per payment, channel and event, so the customer gets it once."""
        template = TEMPLATES.get(name)
        if template is None:
            return
        message = template.format(
            reference=event.reference,
            amount=f"{event.amount:.2f}",
            fee=f"{event.fee:.2f}",
            reason=event.failure_reason or "refused by the biller",
        )
        notification = Notification(
            event.customer_id, event.payment_id, channel, name, message
        )
        if self.store.add(notification):
            self._attempt(notification)

    def run_due(self, now=None) -> int:
        """Try again every message whose retry time has come. Call on a timer."""
        now = now or self.now()
        handled = 0
        for notification in self.store.due(now):
            self._attempt(notification, now)
            handled += 1
        return handled

    def for_user(self, user_id):
        return self.store.for_user(user_id)

    def for_payment(self, payment_id):
        return self.store.for_payment(payment_id)

    def _attempt(self, notification, now=None):
        now = now or self.now()
        notification.attempts += 1
        notification.last_attempt_at = now
        try:
            self.providers[notification.channel].send(
                notification.user_id, notification.message
            )
        except Exception as error:
            if notification.attempts > len(self.gaps):
                notification.status, notification.next_attempt_at = "UNDELIVERED", None
            else:
                gap = self.gaps[notification.attempts - 1]
                notification.next_attempt_at = now + gap
            outcome = f"failed ({type(error).__name__}), now {notification.status}"
        else:
            notification.status, notification.next_attempt_at = "SENT", None
            outcome = "sent"
        self.store.save(notification)
        self.audit.record(
            "system", "NOTIFICATION_ATTEMPT", "notification", notification.id,
            f"{notification.channel} attempt {notification.attempts} {outcome}",
        )
