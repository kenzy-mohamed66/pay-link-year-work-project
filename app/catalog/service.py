"""Biller Catalog (FR-6, FR-7). Stored in memory until the SQL version exists."""
from dataclasses import dataclass, field, replace
from decimal import Decimal
from uuid import uuid4

from app.payments.ports import Service

PROTOCOLS = {"REST", "SOAP", "ASYNC", "BATCH"}


class CatalogError(Exception):
    pass


class NotFound(CatalogError):
    pass


@dataclass
class Biller:
    code: str
    name: str
    protocol: str
    is_active: bool = True
    id: str = field(default_factory=lambda: str(uuid4()))


@dataclass
class BillerService:
    biller_id: str
    name: str
    min_amount: Decimal
    max_amount: Decimal
    input_fields: list
    is_active: bool = True
    id: str = field(default_factory=lambda: str(uuid4()))


class CatalogService:
    def __init__(self, audit):
        self.audit = audit
        self._billers = {}
        self._services = {}

    def add_biller(self, actor, code, name, protocol) -> Biller:
        if protocol not in PROTOCOLS:
            raise CatalogError(f"protocol must be one of {sorted(PROTOCOLS)}")
        if any(b.code == code for b in self._billers.values()):
            raise CatalogError(f"biller code {code} already exists")
        biller = Biller(code, name, protocol)
        self._billers[biller.id] = biller
        self.audit.record(actor, "BILLER_ADDED", "biller", biller.id, code)
        return biller

    def add_service(
        self, actor, biller_id, name, min_amount, max_amount, input_fields
    ) -> BillerService:
        self._find(self._billers, biller_id)
        service = BillerService(
            biller_id, name, min_amount, max_amount, list(input_fields)
        )
        self._check_limits(service)
        self._services[service.id] = service
        self.audit.record(actor, "SERVICE_ADDED", "service", service.id, name)
        return service

    def edit_biller(self, actor, biller_id, **changes) -> Biller:
        biller = self._find(self._billers, biller_id)
        self._apply(biller, changes, {"name", "is_active"})
        self.audit.record(actor, "BILLER_EDITED", "biller", biller.id, str(changes))
        return biller

    def edit_service(self, actor, service_id, **changes) -> BillerService:
        service = self._find(self._services, service_id)
        allowed = {"name", "min_amount", "max_amount", "is_active"}
        self._check_limits(replace(service, **self._only(changes, allowed)))
        self._apply(service, changes, allowed)
        self.audit.record(actor, "SERVICE_EDITED", "service", service.id, str(changes))
        return service

    def active(self):
        """Active billers, each with its active services."""
        return [
            (
                biller,
                [
                    s for s in self._services.values()
                    if s.biller_id == biller.id and s.is_active
                ],
            )
            for biller in self._billers.values()
            if biller.is_active
        ]

    def payable(self, service_id) -> Service | None:
        """The view that Payment Processing reads."""
        service = self._services.get(service_id)
        if service is None:
            return None
        biller = self._billers[service.biller_id]
        return Service(
            id=service.id,
            biller_code=biller.code,
            min_amount=service.min_amount,
            max_amount=service.max_amount,
            is_active=service.is_active and biller.is_active,
            service_code=service.name.upper().replace(" ", "_"),
            input_fields=tuple(service.input_fields),
        )

    def _find(self, table, key):
        if key not in table:
            raise NotFound(f"{key} not found")
        return table[key]

    def _only(self, changes, allowed):
        if set(changes) - allowed:
            raise CatalogError(f"cannot change {sorted(set(changes) - allowed)}")
        return changes

    def _apply(self, item, changes, allowed):
        for name, value in self._only(changes, allowed).items():
            setattr(item, name, value)

    def _check_limits(self, service):
        if not 0 < service.min_amount <= service.max_amount:
            raise CatalogError("limits must satisfy 0 < min <= max")
