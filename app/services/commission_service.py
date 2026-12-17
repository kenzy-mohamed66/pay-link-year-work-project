
from decimal import Decimal

class CommissionService:

    COMMISSION_RATE = Decimal("0.40")

    def calculate_commission(
        self,
        service_fee: Decimal,
        payment_status: str
    ) -> Decimal:

        if service_fee < Decimal("0"):
            raise ValueError("Service fee cannot be negative")

        # Commission is paid only when payment is completed
        if payment_status.strip().upper() != "COMPLETED":
            return Decimal("0.00")

        return service_fee * self.COMMISSION_RATE