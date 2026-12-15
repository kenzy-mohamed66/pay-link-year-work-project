"""Customers: registration, verification level and blocking (FR-1, 2, 21)."""
import re
import threading
from dataclasses import dataclass
from datetime import datetime
from uuid import uuid4

from app.security import check_password, hash_password

PHONE = re.compile(r"01[0125][0-9]{8}")  # Egyptian mobile number


class AccountError(Exception):
    pass


@dataclass
class User:
    id: str
    full_name: str
    phone: str
    role: str = "CUSTOMER"
    verified: bool = False


class AccountService:
    def __init__(self, audit):
        self.audit = audit
        self._users = {}
        self._passwords = {}
        self._support_blocks = set()
        self._blocked_until = {}
        self._lock = threading.Lock()

    def register(self, full_name, phone, role="CUSTOMER") -> User:
        if not full_name.strip():
            raise AccountError("name is required")
        if not PHONE.fullmatch(phone):
            raise AccountError("invalid phone number")
        with self._lock:  # two requests cannot take the same phone
            if any(u.phone == phone for u in self._users.values()):
                raise AccountError("phone number already registered")
            user = User(str(uuid4()), full_name.strip(), phone, role)
            self._users[user.id] = user
        self.audit.record(user.id, "ACCOUNT_REGISTERED", "user", user.id)
        return user

    def get(self, user_id) -> User:
        if user_id not in self._users:
            raise AccountError("account not found")
        return self._users[user_id]

    def set_password(self, user_id, password):
        self.get(user_id)
        self._passwords[user_id] = hash_password(password)

    def authenticate(self, phone, password) -> User | None:
        for user in list(self._users.values()):
            if user.phone == phone:
                stored = self._passwords.get(user.id)
                return user if check_password(password, stored) else None
        return None

    def upgrade(self, actor, user_id):
        self.get(user_id).verified = True
        self.audit.record(actor, "ACCOUNT_VERIFIED", "user", user_id)

    def block_by_support(self, actor, user_id):
        self.get(user_id)
        self._support_blocks.add(user_id)
        self.audit.record(actor, "ACCOUNT_BLOCKED", "user", user_id)

    def unblock(self, actor, user_id):
        self.get(user_id)
        self._support_blocks.discard(user_id)
        self._blocked_until.pop(user_id, None)
        self.audit.record(actor, "ACCOUNT_UNBLOCKED", "user", user_id)

    # -- used by the fraud chain ------------------------------------------

    def is_verified(self, user_id) -> bool:
        user = self._users.get(user_id)
        return user is not None and user.verified

    def is_blocked(self, user_id, now: datetime) -> bool:
        if user_id in self._support_blocks:
            return True
        until = self._blocked_until.get(user_id)
        return until is not None and now < until

    def block(self, user_id, until: datetime):
        """Temporary block that ends by itself (velocity rule)."""
        self._blocked_until[user_id] = until
        self.audit.record("system", "ACCOUNT_BLOCKED", "user", user_id, str(until))
