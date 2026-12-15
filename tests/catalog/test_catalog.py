from decimal import Decimal

import pytest

from app.catalog.service import CatalogError, CatalogService, NotFound


class Audit:
    def __init__(self):
        self.records = []

    def record(self, actor, action, entity_type, entity_id, details=""):
        self.records.append((actor, action, entity_id))


@pytest.fixture
def audit():
    return Audit()


@pytest.fixture
def catalog(audit):
    return CatalogService(audit)


def add_electricity(catalog):
    biller = catalog.add_biller("admin", "ELECTROCO", "ElectroCo", "REST")
    service = catalog.add_service(
        "admin", biller.id, "Electricity bill", Decimal("5"), Decimal("10000"),
        ["meter_number"],
    )
    return biller, service


def test_added_biller_is_listed_with_its_services_and_fields(catalog):
    biller, service = add_electricity(catalog)
    [(listed, services)] = catalog.active()
    assert listed.code == "ELECTROCO"
    assert services[0].input_fields == ["meter_number"]
    payable = catalog.payable(service.id)
    assert (payable.biller_code, payable.is_active) == ("ELECTROCO", True)


@pytest.mark.parametrize("target", ["biller", "service"])
def test_disabled_entries_are_hidden_and_not_payable(catalog, target):
    biller, service = add_electricity(catalog)
    if target == "biller":
        catalog.edit_biller("admin", biller.id, is_active=False)
    else:
        catalog.edit_service("admin", service.id, is_active=False)
    assert all(services == [] for _, services in catalog.active())
    assert catalog.payable(service.id).is_active is False


def test_duplicate_code_and_bad_limits_are_refused(catalog):
    biller, service = add_electricity(catalog)
    with pytest.raises(CatalogError):
        catalog.add_biller("admin", "ELECTROCO", "Again", "REST")
    with pytest.raises(CatalogError):
        catalog.edit_service("admin", service.id, min_amount=Decimal("20000"))
    assert service.min_amount == Decimal("5")


def test_unknown_ids(catalog):
    assert catalog.payable("nope") is None
    with pytest.raises(NotFound):
        catalog.edit_biller("admin", "nope", name="x")


def test_every_change_is_audited_with_the_admin(catalog, audit):
    biller, service = add_electricity(catalog)
    catalog.edit_biller("admin", biller.id, name="ElectroCo Egypt")
    assert [r[:2] for r in audit.records] == [
        ("admin", "BILLER_ADDED"),
        ("admin", "SERVICE_ADDED"),
        ("admin", "BILLER_EDITED"),
    ]
