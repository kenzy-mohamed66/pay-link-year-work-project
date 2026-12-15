from threading import local
from uuid import UUID, uuid4

import psycopg

from app.wallet.service import PAYLINK, LedgerEntry, WalletService

PAYLINK_ID = UUID("00000000-0000-0000-0000-000000000001")


def _uuid(user_id):
    return PAYLINK_ID if user_id == PAYLINK else UUID(str(user_id))


class _DbLock:
    """One transaction and one database-wide lock for each money movement."""

    def __init__(self, dsn):
        self.dsn, self.local = dsn, local()

    def __enter__(self):
        if getattr(self.local, "depth", 0) == 0:
            self.local.conn = psycopg.connect(self.dsn)
            self.local.conn.execute("SELECT pg_advisory_xact_lock(1)")
            self.local.depth = 0
        self.local.depth += 1
        return self.local.conn

    def __exit__(self, error_type, error, traceback):
        self.local.depth -= 1
        if self.local.depth == 0:
            if error_type is None:
                self.local.conn.commit()
            else:
                self.local.conn.rollback()
            self.local.conn.close()


class PostgresWallet(WalletService):
    """Same money rules as WalletService; only the storage is different."""

    def __init__(self, dsn):
        super().__init__()
        self._lock = _DbLock(dsn)

    def _add(self, user_id, entry_type, bucket, amount,
             payment_id=None, agent_id=None):
        with self._lock as conn:
            conn.execute(
                "INSERT INTO wallet (id, user_id) VALUES (%s, %s)"
                " ON CONFLICT (user_id) DO NOTHING",
                (uuid4(), _uuid(user_id)),
            )
            conn.execute(
                "INSERT INTO ledger_entry (id, wallet_id, payment_id, agent_id,"
                " entry_type, bucket, amount) SELECT %s, id, %s, %s, %s, %s, %s"
                " FROM wallet WHERE user_id = %s",
                (uuid4(), payment_id, agent_id, entry_type, bucket, amount,
                 _uuid(user_id)),
            )

    def _has(self, payment, entry_type):
        with self._lock as conn:
            return conn.execute(
                "SELECT 1 FROM ledger_entry"
                " WHERE payment_id = %s AND entry_type = %s",
                (payment.id, entry_type),
            ).fetchone() is not None

    def _balance(self, user_id, bucket):
        with self._lock as conn:
            return conn.execute(
                "SELECT COALESCE(SUM(e.amount), 0.00) FROM ledger_entry e"
                " JOIN wallet w ON w.id = e.wallet_id"
                " WHERE w.user_id = %s AND e.bucket = %s",
                (_uuid(user_id), bucket),
            ).fetchone()[0]

    def history(self, user_id):
        with self._lock as conn:
            rows = conn.execute(
                "SELECT e.entry_type, e.bucket, e.amount, e.payment_id::text,"
                " e.created_at, e.agent_id::text FROM ledger_entry e"
                " JOIN wallet w ON w.id = e.wallet_id WHERE w.user_id = %s"
                " AND (e.bucket = 'AVAILABLE' OR e.entry_type = 'CHARGE')"
                " ORDER BY e.created_at DESC",
                (_uuid(user_id),),
            ).fetchall()
        return [LedgerEntry(user_id, *row) for row in rows]
