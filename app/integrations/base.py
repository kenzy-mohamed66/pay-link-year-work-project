"""What every mock biller integration offers to the adapter."""
import threading
from abc import ABC, abstractmethod
from decimal import Decimal

PAID, FAILED, PENDING = "PAID", "FAILED", "PENDING"


class BaseBillerIntegration(ABC):
    """A mock biller.

    Each biller remembers the payments it received, by PayLink's payment
    reference, like a real biller's own records. That is what a re-query asks
    (FR-13): after a timeout PayLink does not know whether the payment arrived,
    the biller does. The records are shared by all instances of one biller,
    because the factory makes a new instance for every call.
    """

    supports_inquiry = True  # False for a batch biller with no live inquiry

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        cls._records = {}
        cls._records_lock = threading.Lock()

    @abstractmethod
    def pay(
        self,
        service_code: str,
        amount: Decimal,
        customer_data: dict,
        payment_reference: str | None = None,
    ) -> dict:
        pass

    def query(self, payment_reference: str) -> dict:
        """What this biller knows about a payment: found, status, reference."""
        with self._records_lock:
            record = self._records.get(payment_reference)
        if record is None:
            return {"found": False}
        return {"found": True, **record}

    def _remember(self, payment_reference, status, biller_reference=None):
        if not payment_reference:
            return
        with self._records_lock:
            self._records[payment_reference] = {
                "status": status,
                "biller_reference": biller_reference,
            }

    def _update_by_biller_reference(self, biller_reference, status) -> bool:
        with self._records_lock:
            for record in self._records.values():
                if record["biller_reference"] == biller_reference:
                    record["status"] = status
                    return True
        return False

    @classmethod
    def forget_all(cls):
        """Tests only: start from an empty biller."""
        with cls._records_lock:
            cls._records.clear()
