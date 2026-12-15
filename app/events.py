"""Observer pattern: publishers announce an event, observers react to it."""
import logging
from collections import defaultdict

log = logging.getLogger(__name__)


class EventBus:
    """Matches the Events port of Payment Processing: publish(name, payment)."""

    def __init__(self):
        self._observers = defaultdict(list)

    def subscribe(self, name, observer):
        """observer is a function (name, payment)."""
        self._observers[name].append(observer)

    def publish(self, name, payment):
        for observer in list(self._observers[name]):
            try:
                observer(name, payment)
            except Exception:  # one broken observer must not silence the others
                log.exception("observer failed for %s", name)
