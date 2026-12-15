
import pytest

from app.integrations.factory import BillerIntegrationFactory
from app.integrations.electroco import ElectroCoIntegration
from app.integrations.aquaco import AquaCoIntegration
from app.integrations.topupnet import TopUpNetIntegration


def test_factory_returns_electroco():
    integration = BillerIntegrationFactory.get_integration("ElectroCo")
    assert isinstance(integration, ElectroCoIntegration)


def test_factory_returns_aquaco():
    integration = BillerIntegrationFactory.get_integration("AquaCo")
    assert isinstance(integration, AquaCoIntegration)


def test_factory_returns_topupnet():
    integration = BillerIntegrationFactory.get_integration("TopUpNet")
    assert isinstance(integration, TopUpNetIntegration)


def test_factory_rejects_unknown_biller():
    with pytest.raises(ValueError):
        BillerIntegrationFactory.get_integration("UnknownCo")
