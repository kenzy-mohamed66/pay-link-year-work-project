"""RabbitMQ: the app publishes payment events, the workers consume them."""
import os
from decimal import Decimal
from random import randrange
from types import SimpleNamespace

import pytest

from app.broker import QUEUES, handle_delivery
from app.events import PAYMENT_COMPLETED, PAYMENT_EVENTS, PaymentEvent
from app.payments.model import Payment


def event(name=PAYMENT_COMPLETED):
    return PaymentEvent.of(name, Payment(customer_id="sara", amount=Decimal("10.00")))


class Channel:
    """Remembers what the worker answered RabbitMQ."""

    def __init__(self):
        self.answers = []

    def basic_ack(self, delivery_tag):
        self.answers.append(("ack", delivery_tag))

    def basic_nack(self, delivery_tag, requeue):
        self.answers.append(("nack", delivery_tag, requeue))

    def basic_reject(self, delivery_tag, requeue):
        self.answers.append(("reject", delivery_tag, requeue))


def delivery(redelivered=False):
    return SimpleNamespace(delivery_tag=7, redelivered=redelivered)


def test_notifications_hear_only_what_they_send_and_reconciliation_hears_all():
    assert set(QUEUES["notifications"]) == {"payment.completed", "payment.failed"}
    assert set(QUEUES["reconciliation"]) == set(PAYMENT_EVENTS)


def test_a_handled_message_is_acknowledged():
    channel, seen = Channel(), []
    sent = event()
    handle_delivery(channel, delivery(), sent.to_json().encode(),
                    lambda name, e: seen.append((name, e)) or 0)
    assert seen == [(PAYMENT_COMPLETED, sent)]
    assert channel.answers == [("ack", 7)]


def test_a_message_that_fails_once_is_tried_again():
    channel = Channel()
    handle_delivery(channel, delivery(), event().to_json().encode(), lambda n, e: 1)
    assert channel.answers == [("nack", 7, True)]


def test_a_message_that_fails_twice_goes_to_the_dead_letter_queue():
    channel = Channel()
    handle_delivery(channel, delivery(redelivered=True), event().to_json().encode(),
                    lambda n, e: 1)
    assert channel.answers == [("reject", 7, False)]


def test_a_message_that_is_not_an_event_goes_to_the_dead_letter_queue():
    channel = Channel()
    handle_delivery(channel, delivery(), b"not json", lambda n, e: 0)
    assert channel.answers == [("nack", 7, True)]
    handle_delivery(channel, delivery(redelivered=True), b"not json", lambda n, e: 0)
    assert channel.answers[-1] == ("reject", 7, False)


# -- against a real RabbitMQ (CI starts one) ----------------------------------

URL = os.getenv("TEST_RABBITMQ_URL")
needs_rabbitmq = pytest.mark.skipif(not URL, reason="needs a RabbitMQ broker")


@pytest.fixture
def prefix():
    """Own exchange and queues per test, removed afterwards."""
    import pika

    name = f"test{randrange(10**8)}"
    yield name
    connection = pika.BlockingConnection(pika.URLParameters(URL))
    channel = connection.channel()
    for queue in [*QUEUES, "dead"]:
        channel.queue_delete(f"{name}.{queue}")
    channel.exchange_delete(f"{name}.events")
    channel.exchange_delete(f"{name}.dead")
    connection.close()


@needs_rabbitmq
def test_an_event_published_while_no_worker_runs_waits_in_the_queue(prefix):
    from app.broker import RabbitConsumer, RabbitPublisher

    sent = event()
    publisher = RabbitPublisher(URL, prefix=prefix)
    publisher.publish(sent.name, sent)  # no worker is running yet
    publisher.close()

    seen = []
    consumer = RabbitConsumer(URL, "reconciliation", prefix=prefix)
    consumer.run(lambda name, e: seen.append(e) or 0, every=0.2,
                 until=lambda: bool(seen))
    assert seen == [sent]


@needs_rabbitmq
def test_a_message_that_keeps_failing_ends_in_the_dead_letter_queue(prefix):
    import pika

    from app.broker import RabbitConsumer, RabbitPublisher

    sent = event()
    RabbitPublisher(URL, prefix=prefix).publish(sent.name, sent)
    tries = []
    consumer = RabbitConsumer(URL, "notifications", prefix=prefix)
    consumer.run(lambda name, e: tries.append(e) or 1, every=0.2,
                 until=lambda: len(tries) >= 2)

    channel = pika.BlockingConnection(pika.URLParameters(URL)).channel()
    for _ in range(25):  # the reject reaches the dead-letter queue shortly after
        _, _, body = channel.basic_get(f"{prefix}.dead", auto_ack=True)
        if body:
            break
        channel.connection.sleep(0.2)
    assert PaymentEvent.from_json(body) == sent
    assert len(tries) == 2
