"""Fee rules and the promotion, stored in PostgreSQL."""
from dataclasses import astuple, fields

import psycopg

from app.fees.service import FeeRule, Promotion

COLUMNS = ", ".join(f.name for f in fields(FeeRule))


class PostgresFees:
    def __init__(self, dsn):
        self.dsn = dsn

    def _rows(self, sql, *params):
        with psycopg.connect(self.dsn) as conn:
            cursor = conn.execute(sql, params)
            return cursor.fetchall() if cursor.description else []

    def rules(self):
        rows = self._rows(f"SELECT {COLUMNS} FROM fee_rule ORDER BY biller_code")
        return [FeeRule(*row) for row in rows]

    def rule(self, biller_code):
        rows = self._rows(
            f"SELECT {COLUMNS} FROM fee_rule WHERE biller_code = %s", biller_code
        )
        return FeeRule(*rows[0]) if rows else None

    def save_rule(self, rule):
        names = [f.name for f in fields(FeeRule)]
        marks = ", ".join(["%s"] * len(names))
        updates = ", ".join(f"{n} = EXCLUDED.{n}" for n in names[1:])
        self._rows(
            f"INSERT INTO fee_rule ({COLUMNS}) VALUES ({marks})"
            f" ON CONFLICT (biller_code) DO UPDATE SET {updates}",
            *astuple(rule),
        )

    def promotion(self):
        rows = self._rows("SELECT biller_code, start_date, end_date FROM promotion")
        return Promotion(*rows[0]) if rows else None

    def save_promotion(self, promotion):
        self._rows(
            "INSERT INTO promotion (id, biller_code, start_date, end_date)"
            " VALUES (1, %s, %s, %s) ON CONFLICT (id) DO UPDATE SET"
            " biller_code = EXCLUDED.biller_code,"
            " start_date = EXCLUDED.start_date, end_date = EXCLUDED.end_date",
            *astuple(promotion),
        )

    def delete_promotion(self):
        self._rows("DELETE FROM promotion")
