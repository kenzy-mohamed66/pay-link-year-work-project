"""Settlement files and their report lines, stored in PostgreSQL."""
import psycopg

from app.payments.model import Status
from app.reconciliation.service import Item, PaymentRecord, SettlementFile

ITEM_COLUMNS = (
    "reference, biller_amount, payment_id::text, paylink_status, result, note,"
    " reviewed, id::text"
)
FILE_COLUMNS = "biller_code, file_date, uploaded_by, uploaded_at, id::text"


class PostgresReconciliation:
    def __init__(self, dsn):
        self.dsn = dsn

    def save_record(self, event):
        """Insert or update the copy, unless it already holds a newer state."""
        record = PaymentRecord.of(event)
        with psycopg.connect(self.dsn) as conn:
            conn.execute(
                "INSERT INTO reconciliation_payment (payment_id, reference,"
                " service_id, amount, status, awaiting_reconciliation, created_at,"
                " updated_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"
                " ON CONFLICT (payment_id) DO UPDATE SET status = EXCLUDED.status,"
                " amount = EXCLUDED.amount,"
                " awaiting_reconciliation = EXCLUDED.awaiting_reconciliation,"
                " updated_at = EXCLUDED.updated_at"
                " WHERE reconciliation_payment.updated_at <= EXCLUDED.updated_at",
                (record.id, record.reference, record.service_id, record.amount,
                 record.status.value, record.awaiting_reconciliation,
                 record.created_at, record.updated_at),
            )

    def records(self):
        with psycopg.connect(self.dsn) as conn:
            rows = conn.execute(
                "SELECT payment_id::text, reference, service_id::text, amount,"
                " status, awaiting_reconciliation, created_at, updated_at"
                " FROM reconciliation_payment"
            ).fetchall()
        return [
            PaymentRecord(r[0], r[1], r[2], r[3], Status(r[4]), *r[5:]) for r in rows
        ]

    def add_file(self, file):
        with psycopg.connect(self.dsn) as conn:
            conn.execute(
                "INSERT INTO settlement_file (id, biller_code, file_date,"
                " uploaded_by, uploaded_at) VALUES (%s, %s, %s, %s, %s)",
                (file.id, file.biller_code, file.file_date, file.uploaded_by,
                 file.uploaded_at),
            )
            for position, item in enumerate(file.items):
                conn.execute(
                    "INSERT INTO reconciliation_item (id, settlement_file_id,"
                    " position, payment_id, reference, biller_amount,"
                    " paylink_status, result, note, reviewed)"
                    " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (item.id, file.id, position, item.payment_id, item.reference,
                     item.biller_amount, item.paylink_status, item.result,
                     item.note, item.reviewed),
                )

    def get_file(self, file_id):
        try:
            with psycopg.connect(self.dsn) as conn:
                row = conn.execute(
                    f"SELECT {FILE_COLUMNS} FROM settlement_file WHERE id = %s",
                    (file_id,),
                ).fetchone()
                return self._file(conn, row) if row else None
        except psycopg.errors.InvalidTextRepresentation:  # not a UUID
            return None

    def files(self):
        with psycopg.connect(self.dsn) as conn:
            rows = conn.execute(
                f"SELECT {FILE_COLUMNS} FROM settlement_file ORDER BY uploaded_at DESC"
            ).fetchall()
            return [self._file(conn, row) for row in rows]

    def item(self, item_id):
        try:
            with psycopg.connect(self.dsn) as conn:
                row = conn.execute(
                    f"SELECT {ITEM_COLUMNS} FROM reconciliation_item WHERE id = %s",
                    (item_id,),
                ).fetchone()
        except psycopg.errors.InvalidTextRepresentation:
            return None
        return Item(*row) if row else None

    def save_item(self, item):
        with psycopg.connect(self.dsn) as conn:
            conn.execute(
                "UPDATE reconciliation_item SET reviewed = %s WHERE id = %s",
                (item.reviewed, item.id),
            )

    @staticmethod
    def _file(conn, row):
        code, file_date, uploaded_by, uploaded_at, file_id = row
        items = conn.execute(
            f"SELECT {ITEM_COLUMNS} FROM reconciliation_item"
            " WHERE settlement_file_id = %s ORDER BY position",
            (file_id,),
        ).fetchall()
        return SettlementFile(
            code, file_date, uploaded_by, [Item(*r) for r in items], uploaded_at, file_id
        )
