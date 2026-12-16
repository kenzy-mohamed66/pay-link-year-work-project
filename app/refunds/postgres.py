from uuid import UUID

import psycopg
from psycopg.errors import UniqueViolation

from app.refunds.service import DuplicateRefund, RefundRequest

COLUMNS = (
    "id::text, payment_id::text, customer_id::text, amount, reason, status,"
    " decided_by, decision_reason, requested_at, decided_at"
)


def _item(row):
    return RefundRequest(
        payment_id=row[1], customer_id=row[2], amount=row[3], reason=row[4],
        status=row[5], decided_by=row[6], decision_reason=row[7], id=row[0],
        requested_at=row[8], decided_at=row[9],
    )


class PostgresRefunds:
    def __init__(self, dsn):
        self.dsn = dsn

    def _rows(self, sql, params):
        with psycopg.connect(self.dsn) as conn:
            return conn.execute(sql, params).fetchall()

    def add(self, item):
        try:
            with psycopg.connect(self.dsn) as conn:
                conn.execute(
                    "INSERT INTO refund_request (id, payment_id, customer_id, amount,"
                    " reason, status, requested_at) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (UUID(item.id), UUID(item.payment_id), UUID(item.customer_id),
                     item.amount, item.reason, item.status, item.requested_at),
                )
        except UniqueViolation:
            raise DuplicateRefund("this payment already has a refund request") from None

    def get(self, request_id):
        try:
            key = UUID(str(request_id))
        except ValueError:
            return None
        rows = self._rows(f"SELECT {COLUMNS} FROM refund_request WHERE id = %s", (key,))
        return _item(rows[0]) if rows else None

    def decide(self, request_id, status, actor, reason):
        """One UPDATE decides it, so only one caller can win."""
        rows = self._rows(
            "UPDATE refund_request SET status = %s, decided_by = %s,"
            " decision_reason = %s, decided_at = now()"
            f" WHERE id = %s AND status = 'PENDING' RETURNING {COLUMNS}",
            (status, actor, reason or None, UUID(str(request_id))),
        )
        return _item(rows[0]) if rows else None

    def listing(self, customer_id=None, status=None):
        rows = self._rows(
            f"SELECT {COLUMNS} FROM refund_request"
            " WHERE (%(c)s::uuid IS NULL OR customer_id = %(c)s::uuid)"
            " AND (%(s)s::text IS NULL OR status = %(s)s::text)"
            " ORDER BY requested_at DESC",
            {"c": customer_id, "s": status},
        )
        return [_item(row) for row in rows]
