"""PostgreSQL implementation of the biller catalog."""
from decimal import Decimal
from uuid import UUID, uuid4

import psycopg
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row

from app.catalog.service import (
    Biller,
    BillerService,
    CatalogError,
    NotFound,
    PROTOCOLS,
)
from app.payments.ports import Service


class PostgresCatalogService:
    def __init__(self, audit, dsn):
        self.audit = audit
        self.dsn = dsn

    def _uuid(self, value):
        return UUID(str(value))

    def add_biller(self, actor, code, name, protocol):
        if protocol not in PROTOCOLS:
            raise CatalogError(f"protocol must be one of {sorted(PROTOCOLS)}")

        biller = Biller(code, name, protocol, id=str(uuid4()))

        try:
            with psycopg.connect(self.dsn) as conn:
                conn.execute(
                    """
                    INSERT INTO biller (id, code, name, protocol, is_active)
                    VALUES (%s, %s, %s, %s, TRUE)
                    """,
                    (self._uuid(biller.id), code, name, protocol),
                )
        except UniqueViolation:
            raise CatalogError(f"biller code {code} already exists") from None

        self.audit.record(actor, "BILLER_ADDED", "biller", biller.id, code)
        return biller

    def add_service(
        self, actor, biller_id, name, min_amount, max_amount, input_fields
    ):
        if not 0 < min_amount <= max_amount:
            raise CatalogError("limits must satisfy 0 < min <= max")

        service = BillerService(
            str(biller_id),
            name,
            min_amount,
            max_amount,
            list(input_fields),
            id=str(uuid4()),
        )

        with psycopg.connect(self.dsn) as conn:
            biller = conn.execute(
                "SELECT id FROM biller WHERE id = %s",
                (self._uuid(biller_id),),
            ).fetchone()
            if biller is None:
                raise NotFound(f"{biller_id} not found")

            conn.execute(
                """
                INSERT INTO biller_service
                    (id, biller_id, name, min_amount, max_amount, is_active)
                VALUES (%s, %s, %s, %s, %s, TRUE)
                """,
                (
                    self._uuid(service.id),
                    self._uuid(biller_id),
                    name,
                    min_amount,
                    max_amount,
                ),
            )

            for field_name in service.input_fields:
                conn.execute(
                    """
                    INSERT INTO service_input_field
                        (id, service_id, field_name, label, is_required)
                    VALUES (%s, %s, %s, %s, TRUE)
                    """,
                    (uuid4(), self._uuid(service.id), field_name, field_name),
                )

        self.audit.record(actor, "SERVICE_ADDED", "service", service.id, name)
        return service

    def edit_biller(self, actor, biller_id, **changes):
        allowed = {"name", "is_active"}
        self._validate_changes(changes, allowed)

        with psycopg.connect(self.dsn, row_factory=dict_row) as conn:
            row = conn.execute(
                "SELECT * FROM biller WHERE id = %s",
                (self._uuid(biller_id),),
            ).fetchone()
            if row is None:
                raise NotFound(f"{biller_id} not found")

            for key, value in changes.items():
                row[key] = value

            conn.execute(
                """
                UPDATE biller SET name = %s, is_active = %s
                WHERE id = %s
                """,
                (row["name"], row["is_active"], self._uuid(biller_id)),
            )

        biller = self._biller(row)
        self.audit.record(
            actor, "BILLER_EDITED", "biller", biller.id, str(changes)
        )
        return biller

    def edit_service(self, actor, service_id, **changes):
        allowed = {"name", "min_amount", "max_amount", "is_active"}
        self._validate_changes(changes, allowed)

        with psycopg.connect(self.dsn, row_factory=dict_row) as conn:
            row = conn.execute(
                "SELECT * FROM biller_service WHERE id = %s",
                (self._uuid(service_id),),
            ).fetchone()
            if row is None:
                raise NotFound(f"{service_id} not found")

            row.update(changes)
            if not 0 < row["min_amount"] <= row["max_amount"]:
                raise CatalogError("limits must satisfy 0 < min <= max")

            conn.execute(
                """
                UPDATE biller_service
                SET name = %s, min_amount = %s, max_amount = %s, is_active = %s
                WHERE id = %s
                """,
                (
                    row["name"],
                    row["min_amount"],
                    row["max_amount"],
                    row["is_active"],
                    self._uuid(service_id),
                ),
            )

        service = self._service(row, self._input_fields(service_id))
        self.audit.record(
            actor, "SERVICE_EDITED", "service", service.id, str(changes)
        )
        return service

    def active(self):
        with psycopg.connect(self.dsn, row_factory=dict_row) as conn:
            biller_rows = conn.execute(
                "SELECT * FROM biller WHERE is_active = TRUE ORDER BY name"
            ).fetchall()

            result = []
            for biller_row in biller_rows:
                service_rows = conn.execute(
                    """
                    SELECT * FROM biller_service
                    WHERE biller_id = %s AND is_active = TRUE
                    ORDER BY name
                    """,
                    (biller_row["id"],),
                ).fetchall()

                services = [
                    self._service(row, self._input_fields(row["id"], conn))
                    for row in service_rows
                ]
                result.append((self._biller(biller_row), services))

            return result

    def payable(self, service_id) -> Service | None:
        with psycopg.connect(self.dsn, row_factory=dict_row) as conn:
            row = conn.execute(
                """
               SELECT s.id, b.code, s.min_amount, s.max_amount,
       s.name,
       (s.is_active AND b.is_active) AS is_active
FROM biller_service s
JOIN biller b ON b.id = s.biller_id
WHERE s.id = %s
                """,
                (self._uuid(service_id),),
            ).fetchone()

        if row is None:
            return None

        return Service(
    id=str(row["id"]),
    biller_code=row["code"],
    min_amount=row["min_amount"],
    max_amount=row["max_amount"],
    is_active=row["is_active"],
    service_code=row["name"].upper().replace(" ", "_"),
    input_fields=tuple(self._input_fields(service_id)),
)
        
    def _input_fields(self, service_id, conn=None):
        if conn is not None:
            rows = conn.execute(
                """
                SELECT field_name FROM service_input_field
                WHERE service_id = %s ORDER BY field_name
                """,
                (self._uuid(service_id),),
            ).fetchall()
        else:
            with psycopg.connect(self.dsn, row_factory=dict_row) as connection:
                rows = connection.execute(
                    """
                    SELECT field_name FROM service_input_field
                    WHERE service_id = %s ORDER BY field_name
                    """,
                    (self._uuid(service_id),),
                ).fetchall()

        return [row["field_name"] for row in rows]

    def _validate_changes(self, changes, allowed):
        invalid = set(changes) - allowed
        if invalid:
            raise CatalogError(f"cannot change {sorted(invalid)}")

    def _biller(self, row):
        return Biller(
            row["code"],
            row["name"],
            row["protocol"],
            row["is_active"],
            str(row["id"]),
        )

    def _service(self, row, input_fields):
        return BillerService(
            str(row["biller_id"]),
            row["name"],
            Decimal(row["min_amount"]),
            Decimal(row["max_amount"]),
            input_fields,
            row["is_active"],
            str(row["id"]),
        )

