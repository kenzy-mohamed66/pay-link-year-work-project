"""Notifications stored in PostgreSQL, so a pending retry survives a restart."""
from dataclasses import fields

import psycopg

from app.notifications.service import Notification

NAMES = [f.name for f in fields(Notification)]
SELECT = (
    "SELECT user_id::text, payment_id::text, channel, template_code, message,"
    " status, attempts, last_attempt_at, next_attempt_at, id::text FROM notification"
)


class PostgresNotifications:
    def __init__(self, dsn):
        self.dsn = dsn

    def _rows(self, sql, *params):
        with psycopg.connect(self.dsn) as conn:
            cursor = conn.execute(sql, params)
            return cursor.fetchall() if cursor.description else []

    def add(self, n) -> bool:
        """False if this payment already has this message on this channel
        (the unique index notification_once)."""
        rows = self._rows(
            "INSERT INTO notification (id, user_id, payment_id, channel,"
            " template_code, message, status, attempts, last_attempt_at,"
            " next_attempt_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
            " ON CONFLICT (payment_id, channel, template_code) DO NOTHING"
            " RETURNING id",
            n.id, n.user_id, n.payment_id, n.channel, n.template_code, n.message,
            n.status, n.attempts, n.last_attempt_at, n.next_attempt_at,
        )
        return bool(rows)

    def save(self, n):
        self._rows(
            "UPDATE notification SET status = %s, attempts = %s,"
            " last_attempt_at = %s, next_attempt_at = %s WHERE id = %s",
            n.status, n.attempts, n.last_attempt_at, n.next_attempt_at, n.id,
        )

    def due(self, now):
        rows = self._rows(
            SELECT + " WHERE status = 'PENDING' AND next_attempt_at <= %s"
            " ORDER BY next_attempt_at", now,
        )
        return [Notification(*row) for row in rows]

    def for_payment(self, payment_id):
        rows = self._rows(
            SELECT + " WHERE payment_id = %s ORDER BY created_at", payment_id
        )
        return [Notification(*row) for row in rows]

    def for_user(self, user_id):
        rows = self._rows(
            SELECT + " WHERE user_id = %s ORDER BY created_at DESC, channel", user_id
        )
        return [Notification(*row) for row in rows]
