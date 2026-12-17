
"""PostgreSQL implementation of the payment repository port."""

import logging
from contextlib import contextmanager
from threading import local
from uuid import UUID

import psycopg
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.events import PaymentEvent
from app.payments.model import Payment, Status
from app.payments.repository import DuplicateKey

log = logging.getLogger(__name__)


def _uuid(value):
    """Convert an application ID to a PostgreSQL UUID."""
    return UUID(str(value)) if value is not None else None


class PostgresPayments:
    """Persistent payment storage with transaction-scoped row locking."""

    def __init__(self, dsn):
        self.dsn = dsn
        self._local = local()

    @contextmanager
    def _connection(self):
        active = getattr(self._local, "connection", None)

        if active is not None:
            yield active
        else:
            with psycopg.connect(
                self.dsn,
                row_factory=dict_row
            ) as conn:
                yield conn

    @contextmanager
    def lock(self, payment_id):
        """Lock a payment row until the outer transaction finishes."""
        active = getattr(self._local, "connection", None)

        if active is not None:
            yield active
            return

        with psycopg.connect(
            self.dsn,
            row_factory=dict_row
        ) as conn:
            self._local.connection = conn

            try:
                with conn.transaction():
                    conn.execute(
                        "SELECT id FROM payment WHERE id = %s FOR UPDATE",
                        (_uuid(payment_id),),
                    )
                    yield conn
            finally:
                self._local.connection = None

    def add(self, payment):
        """Atomically claim the idempotency key and insert the payment."""
        try:
            with psycopg.connect(
                self.dsn,
                row_factory=dict_row
            ) as conn:
                with conn.transaction():

                    if payment.idempotency_key:
                        conn.execute(
                            """
                            UPDATE payment
                            SET idempotency_key = NULL
                            WHERE customer_id = %s
                              AND idempotency_key = %s
                              AND key_expires_at <= %s
                            """,
                            (
                                _uuid(payment.customer_id),
                                payment.idempotency_key,
                                payment.created_at,
                            ),
                        )

                    conn.execute(
                        """
                        INSERT INTO payment (
                            id, reference, customer_id, agent_id, service_id,
                            input_values, amount, fee_amount, total_amount,
                            status, idempotency_key, request_hash, key_expires_at,
                            biller_reference, failure_reason, retry_count,
                            next_retry_at, awaiting_reconciliation, created_at
                        )
                        VALUES (
                            %s, %s, %s, %s, %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                        )
                        """,
                        (
                            _uuid(payment.id),
                            payment.reference,
                            _uuid(payment.customer_id),
                            _uuid(payment.agent_id),
                            _uuid(payment.service_id),
                            Jsonb(payment.fields),
                            payment.amount,
                            payment.fee,
                            payment.total,
                            payment.status.value,
                            payment.idempotency_key,
                            payment.request_hash,
                            payment.key_expires_at,
                            payment.biller_reference,
                            payment.failure_reason,
                            payment.retry_count,
                            payment.next_retry_at,
                            payment.awaiting_reconciliation,
                            payment.created_at,
                        ),
                    )

            payment._persisted_history_count = 0

        except UniqueViolation:
            if payment.idempotency_key:
                existing = self._find_by_key(
                    payment.customer_id,
                    payment.idempotency_key
                )

                if existing is not None:
                    raise DuplicateKey(existing) from None

            raise

    def _find_by_key(self, customer_id, key):
        with self._connection() as conn:
            row = conn.execute(
                """
                SELECT * FROM payment
                WHERE customer_id = %s AND idempotency_key = %s
                """,
                (_uuid(customer_id), key),
            ).fetchone()

            return self._to_payment(conn, row) if row else None

    def save(self, payment, events=()):
        """Update a payment, append its new history entries and store its events
        in the outbox, all in one transaction."""
        with self._connection() as conn:
            conn.execute(
                """
                UPDATE payment SET
                    status = %s,
                    input_values = %s,
                    amount = %s,
                    fee_amount = %s,
                    total_amount = %s,
                    biller_reference = %s,
                    failure_reason = %s,
                    retry_count = %s,
                    next_retry_at = %s,
                    awaiting_reconciliation = %s,
                    updated_at = now()
                WHERE id = %s
                """,
                (
                    payment.status.value,
                    Jsonb(payment.fields),
                    payment.amount,
                    payment.fee,
                    payment.total,
                    payment.biller_reference,
                    payment.failure_reason,
                    payment.retry_count,
                    payment.next_retry_at,
                    payment.awaiting_reconciliation,
                    _uuid(payment.id),
                ),
            )

            count = getattr(payment, "_persisted_history_count", 0)

            for old_status, new_status, reason, changed_at in payment.history[count:]:
                conn.execute(
                    """
                    INSERT INTO payment_status_history (
                        id, payment_id, from_status, to_status, reason, changed_at
                    )
                    VALUES (gen_random_uuid(), %s, %s, %s, %s, %s)
                    """,
                    (
                        _uuid(payment.id),
                        old_status,
                        new_status,
                        reason,
                        changed_at,
                    ),
                )

            for event in events:
                conn.execute(
                    """
                    INSERT INTO outbox_event (id, name, payload)
                    VALUES (%s, %s, %s)
                    """,
                    (
                        _uuid(event.event_id),
                        event.name,
                        Jsonb(event.to_dict()),
                    ),
                )

            payment._persisted_history_count = len(payment.history)

    def relay_events(self, publish, limit=100) -> int:
        """Publish unsent events in order; stop at the first failure.

        SKIP LOCKED lets two relays (a request and the timer) run at once
        without sending the same event twice. If the process stops after
        publishing but before the commit, the event is sent again: consumers
        must accept a repeated event.
        """
        sent = 0

        with psycopg.connect(
            self.dsn,
            row_factory=dict_row
        ) as conn:
            with conn.transaction():
                rows = conn.execute(
                    """
                    SELECT seq, payload
                    FROM outbox_event
                    WHERE sent_at IS NULL
                    ORDER BY seq
                    LIMIT %s
                    FOR UPDATE SKIP LOCKED
                    """,
                    (limit,),
                ).fetchall()

                for row in rows:
                    event = PaymentEvent.from_dict(row["payload"])

                    try:
                        publish(event.name, event)

                    except Exception:
                        log.warning(
                            "event %s not sent, will retry",
                            event.name,
                            exc_info=True,
                        )
                        break

                    conn.execute(
                        """
                        UPDATE outbox_event
                        SET sent_at = now()
                        WHERE seq = %s
                        """,
                        (row["seq"],),
                    )

                    sent += 1

        return sent

    def get(self, payment_id):
        try:
            key = _uuid(payment_id)

        except ValueError:
            return None

        with self._connection() as conn:
            row = conn.execute(
                "SELECT * FROM payment WHERE id = %s",
                (key,),
            ).fetchone()

            return self._to_payment(conn, row) if row else None

    def all(self):
        with self._connection() as conn:
            rows = conn.execute(
                "SELECT * FROM payment ORDER BY created_at"
            ).fetchall()

            return [
                self._to_payment(conn, row)
                for row in rows
            ]

    def for_customer(self, customer_id):
        """Return only payments belonging to one customer."""
        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM payment
                WHERE customer_id = %s
                ORDER BY created_at
                """,
                (_uuid(customer_id),),
            ).fetchall()

            return [
                self._to_payment(conn, row)
                for row in rows
            ]

    def sent_without_answer(self):
        """Find payments that may have been stranded during a biller call."""
        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM payment
                WHERE status = 'SENT_TO_BILLER'
                ORDER BY created_at
                """
            ).fetchall()

            return [
                self._to_payment(conn, row)
                for row in rows
            ]

    def due_for_retry(self, now):
        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM payment
                WHERE next_retry_at IS NOT NULL AND next_retry_at <= %s
                ORDER BY next_retry_at
                """,
                (now,),
            ).fetchall()

            return [
                self._to_payment(conn, row)
                for row in rows
            ]

    def _to_payment(self, conn, row):
        history_rows = conn.execute(
            """
            SELECT from_status, to_status, reason, changed_at
            FROM payment_status_history
            WHERE payment_id = %s
            ORDER BY changed_at, id
            """,
            (row["id"],),
        ).fetchall()

        payment = Payment(
            customer_id=str(row["customer_id"]),
            service_id=str(row["service_id"]),
            amount=row["amount"],
            fee=row["fee_amount"],
            agent_id=str(row["agent_id"]) if row["agent_id"] else None,
            fields=row["input_values"],
            idempotency_key=row["idempotency_key"],
            request_hash=row["request_hash"].strip(),
            key_expires_at=row["key_expires_at"],
            status=Status(row["status"]),
            id=str(row["id"]),
            reference=row["reference"],
            created_at=row["created_at"],
            biller_reference=row["biller_reference"],
            failure_reason=row["failure_reason"],
            retry_count=row["retry_count"],
            next_retry_at=row["next_retry_at"],
            awaiting_reconciliation=row["awaiting_reconciliation"],
        )

        payment.history = [
            (
                item["from_status"],
                item["to_status"],
                item["reason"] or "",
                item["changed_at"],
            )
            for item in history_rows
        ]

        payment._persisted_history_count = len(payment.history)

        return payment
