"""Simulated SMS and push providers. A real one only needs send(user_id, message)."""
import logging

log = logging.getLogger(__name__)


class SimulatedProvider:
    """Logs the message. With down=True it fails, to show hard case 5."""

    def __init__(self, channel, down=False):
        self.channel, self.down = channel, down

    def send(self, user_id, message):
        if self.down:
            raise ConnectionError(f"{self.channel} provider is down")
        log.info("%s to %s: %s", self.channel, user_id, message)
