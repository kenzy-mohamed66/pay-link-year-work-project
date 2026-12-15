
from collections import defaultdict, deque
from datetime import datetime, timedelta

class FraudService:

    MAX_ATTEMPTS = 5
    TIME_WINDOW = timedelta(seconds=60)
    BLOCK_DURATION = timedelta(minutes=10)

    def __init__(self):
        self.attempts = defaultdict(deque)
        self.blocked_until = {}

    def record_attempt(self, account_id: str, now: datetime = None) -> bool:
        current_time = now or datetime.now()

        # Check whether account is currently blocked
        if self.is_blocked(account_id, current_time):
            return False

        account_attempts = self.attempts[account_id]

        # Remove attempts older than 60 seconds
        while (
            account_attempts
            and current_time - account_attempts[0] >= self.TIME_WINDOW
        ):
            account_attempts.popleft()

        # Record the new attempt
        account_attempts.append(current_time)

        # Block after more than 5 attempts within 60 seconds
        if len(account_attempts) > self.MAX_ATTEMPTS:
            self.blocked_until[account_id] = (
                current_time + self.BLOCK_DURATION
            )
            return False

        return True

    def is_blocked(self, account_id: str, now: datetime = None) -> bool:
        current_time = now or datetime.now()

        blocked_time = self.blocked_until.get(account_id)

        if blocked_time is None:
            return False

        # Automatically unblock after 10 minutes
        if current_time >= blocked_time:
            del self.blocked_until[account_id]
            self.attempts[account_id].clear()
            return False

        return True