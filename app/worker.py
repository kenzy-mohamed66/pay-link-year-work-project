"""A RabbitMQ worker, run in its own container:

    python -m app.worker notifications   # sends SMS and push, retries them
    python -m app.worker reconciliation  # keeps reconciliation's copy of payments

The broker feeds a local EventBus, so the same observers (Observer pattern) run
here as in the app when no broker is configured.
"""
import logging
import os
import sys
import time

from pika.exceptions import AMQPError

from app.broker import QUEUES, RabbitConsumer
from app.events import EventBus

log = logging.getLogger("app.worker")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1 or argv[0] not in QUEUES:
        sys.exit(f"usage: python -m app.worker {'|'.join(QUEUES)}")
    name, url = argv[0], os.environ["RABBITMQ_URL"]
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")

    from app import wiring  # builds the services from DATABASE_URL

    bus, tick = EventBus(), None
    if name == "notifications":
        wiring.notifications.attach(bus)
        tick = wiring.notifications.run_due  # retries of failed messages
    else:
        wiring.reconciliation.attach(bus)

    log.info("%s worker started", name)
    while True:
        try:
            RabbitConsumer(url, name).run(bus.publish, tick=tick)
        except (AMQPError, OSError):
            log.warning("lost the connection to RabbitMQ, retrying in 5 s")
            time.sleep(5)


if __name__ == "__main__":
    main()
