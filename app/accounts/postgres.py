from uuid import UUID, uuid4

import psycopg
from psycopg.errors import UniqueViolation

from app.accounts.service import PHONE, AccountError, User
from app.security import check_password, hash_password


class PostgresAudit:
    def __init__(self, dsn):
        self.dsn = dsn

    def record(self, actor, action, entity_type, entity_id, details=""):
        with psycopg.connect(self.dsn) as conn:
            conn.execute(
                "INSERT INTO audit_log (id, actor_id, action, entity_type,"
                " entity_id, details) VALUES (%s, %s, %s, %s, %s, %s)",
                (uuid4(), actor, action, entity_type, str(entity_id), details),
            )


def _uuid(value):
    try:
        return UUID(str(value))
    except ValueError:
        raise AccountError("account not found") from None


class PostgresAccounts:
    def __init__(self, audit, dsn):
        self.audit, self.dsn = audit, dsn

    def _run(self, sql, *params):
        with psycopg.connect(self.dsn) as conn:
            cursor = conn.execute(sql, params)
            return cursor.fetchone() if cursor.description else None

    def register(self, full_name, phone, role="CUSTOMER"):
        if not full_name.strip():
            raise AccountError("name is required")
        if not PHONE.fullmatch(phone):
            raise AccountError("invalid phone number")
        user = User(str(uuid4()), full_name.strip(), phone, role)
        try:
            self._run(
                "INSERT INTO app_user (id, full_name, phone, role)"
                " VALUES (%s, %s, %s, %s)",
                user.id, user.full_name, phone, role,
            )
        except UniqueViolation:
            raise AccountError("phone number already registered") from None
        self.audit.record(user.id, "ACCOUNT_REGISTERED", "user", user.id)
        return user

    def get(self, user_id):
        row = self._run(
            "SELECT full_name, phone, role, verified FROM app_user WHERE id = %s",
            _uuid(user_id),
        )
        if row is None:
            raise AccountError("account not found")
        return User(str(user_id), *row)

    def set_password(self, user_id, password):
        self.get(user_id)
        self._run(
            "UPDATE app_user SET password_hash = %s WHERE id = %s",
            hash_password(password), _uuid(user_id),
        )

    def authenticate(self, phone, password):
        row = self._run(
            "SELECT id::text, password_hash FROM app_user WHERE phone = %s", phone
        )
        if row is None or not check_password(password, row[1]):
            return None
        return self.get(row[0])

    def _change(self, actor, user_id, assignment, action):
        self.get(user_id)
        self._run(f"UPDATE app_user SET {assignment} WHERE id = %s", _uuid(user_id))
        self.audit.record(actor, action, "user", user_id)

    def upgrade(self, actor, user_id):
        self._change(actor, user_id, "verified = TRUE", "ACCOUNT_VERIFIED")

    def block_by_support(self, actor, user_id):
        self._change(actor, user_id, "support_blocked = TRUE", "ACCOUNT_BLOCKED")

    def unblock(self, actor, user_id):
        self._change(
            actor, user_id,
            "support_blocked = FALSE, blocked_until = NULL", "ACCOUNT_UNBLOCKED",
        )

    def is_verified(self, user_id):
        return self.get(user_id).verified

    def is_blocked(self, user_id, now):
        row = self._run(
            "SELECT support_blocked OR COALESCE(blocked_until > %s, FALSE)"
            " FROM app_user WHERE id = %s",
            now, _uuid(user_id),
        )
        return bool(row and row[0])

    def block(self, user_id, until):
        self._run(
            "UPDATE app_user SET blocked_until = %s WHERE id = %s",
            until, _uuid(user_id),
        )
        self.audit.record("system", "ACCOUNT_BLOCKED", "user", user_id, str(until))
