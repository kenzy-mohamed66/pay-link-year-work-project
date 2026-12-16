"""RabbitMQ: payment events leave the app and reach the workers (ADR 2).

  app --publish--> exchange paylink.events (topic, routing key = event name)
                     |-- queue paylink.notifications  (completed, failed)
                     `-- queue paylink.reconciliation (every payment event)
  a message that fails twice --> exchange/queue paylink.dead

Queues are durable and messages persistent, so an event waits in its queue
while a worker is stopped. Both sides declare the same queues, whichever starts
first.
"""
import logging
import threading
import time

import pika
from pika.exceptions import AMQPError

from app.events import PAYMENT_COMPLETED, PAYMENT_EVENTS, PAYMENT_FAILED, PaymentEvent

log = logging.getLogger(__name__)

QUEUES = {
    "notifications": (PAYMENT_COMPLETED, PAYMENT_FAILED),
    "reconciliation": PAYMENT_EVENTS,
}


def parameters(url):
    params = pika.URLParameters(url)
    params.socket_timeout = 5  # a broker that is down must not hold up a payment
    params.blocked_connection_timeout = 10
    return params


def declare(channel, prefix):
    """Create the exchanges and queues if they do not exist. Returns the exchange."""
    events, dead = f"{prefix}.events", f"{prefix}.dead"
    channel.exchange_declare(events, exchange_type="topic", durable=True)
    channel.exchange_declare(dead, exchange_type="fanout", durable=True)
    channel.queue_declare(dead, durable=True)
    channel.queue_bind(dead, dead)
    for queue, names in QUEUES.items():
        name = f"{prefix}.{queue}"
        channel.queue_declare(
            name, durable=True, arguments={"x-dead-letter-exchange": dead}
        )
        for event in names:
            channel.queue_bind(name, events, routing_key=event)
    return events


class RabbitPublisher:
    """The Events port of Payment Processing, backed by RabbitMQ. publish raises
    when the broker does not confirm, so the event stays in the outbox."""

    def __init__(self, url, prefix="paylink"):
        self.params, self.prefix = parameters(url), prefix
        self._lock = threading.Lock()  # one connection, shared by request threads
        self._connection = self._channel = self._exchange = None

    def publish(self, name, event):
        body = event.to_json().encode()
        properties = pika.BasicProperties(
            content_type="application/json",
            delivery_mode=2,  # persistent: survives a broker restart
            message_id=event.event_id,
            type=name,
        )
        with self._lock:
            for attempt in (1, 2):  # the broker may have dropped an idle connection
                try:
                    self._open().basic_publish(
                        self._exchange, name, body, properties, mandatory=True
                    )
                    return
                except (AMQPError, OSError):
                    self._close()
                    if attempt == 2:
                        raise

    def close(self):
        with self._lock:
            self._close()

    def _open(self):
        if self._connection is None or self._connection.is_closed:
            self._connection = pika.BlockingConnection(self.params)
            self._channel = self._connection.channel()
            self._channel.confirm_delivery()  # basic_publish waits for the broker
            self._exchange = declare(self._channel, self.prefix)
        return self._channel

    def _close(self):
        if self._connection is not None and self._connection.is_open:
            try:
                self._connection.close()
            except (AMQPError, OSError):
                pass
        self._connection = self._channel = None


def handle_delivery(channel, method, body, handle):
    """handle(name, event) returns how many observers failed. A message that
    fails is tried once more, then moved to the dead-letter queue."""
    try:
        event = PaymentEvent.from_json(body)
        failed = handle(event.name, event)
    except Exception:
        log.exception("could not handle a message")
        failed = 1
    if not failed:
        channel.basic_ack(delivery_tag=method.delivery_tag)
    elif method.redelivered:
        log.error("message failed twice, moved to the dead-letter queue")
        channel.basic_reject(delivery_tag=method.delivery_tag, requeue=False)
    else:
        channel.basic_nack(delivery_tag=method.delivery_tag, requeue=True)


class RabbitConsumer:
    def __init__(self, url, queue, prefix="paylink"):
        if queue not in QUEUES:
            raise ValueError(f"unknown queue {queue!r}")
        self.params, self.queue, self.prefix = parameters(url), queue, prefix

    def run(self, handle, tick=None, every=10.0, until=None):
        """Deliver messages to handle(name, event) and call tick() every
        `every` seconds, until until() is true (forever by default)."""
        connection = pika.BlockingConnection(self.params)
        try:
            channel = connection.channel()
            declare(channel, self.prefix)
            channel.basic_qos(prefetch_count=10)
            channel.basic_consume(
                f"{self.prefix}.{self.queue}",
                lambda ch, method, _, body: handle_delivery(ch, method, body, handle),
            )
            last_tick = time.monotonic()
            while not (until and until()):
                connection.process_data_events(time_limit=every)
                if tick and time.monotonic() - last_tick >= every:
                    last_tick = time.monotonic()
                    try:
                        tick()
                    except Exception:
                        log.exception("timer task failed")
        finally:
            if connection.is_open:
                connection.close()
