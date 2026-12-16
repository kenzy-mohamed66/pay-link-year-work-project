from abc import ABC, abstractmethod
from decimal import Decimal


class BaseBillerIntegration(ABC):

    @abstractmethod
    def pay(
        self,
        service_code: str,
        amount: Decimal,
        customer_data: dict
    ) -> dict:
        pass
