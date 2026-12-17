
from .electroco import ElectroCoIntegration
from .aquaco import AquaCoIntegration
from .topupnet import TopUpNetIntegration
from .netco import NetCoIntegration


class BillerIntegrationFactory:

    @staticmethod
    def get_integration(biller_name: str):

        integrations = {
            "electroco": ElectroCoIntegration,
            "aquaco": AquaCoIntegration,
            "topupnet": TopUpNetIntegration,
            "netco": NetCoIntegration
        }

        biller_key = biller_name.strip().lower()

        integration_class = integrations.get(biller_key)

        if integration_class is None:
            raise ValueError(f"Unsupported biller: {biller_name}")

        return integration_class()
