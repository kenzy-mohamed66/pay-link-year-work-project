
from decimal import Decimal
from .base import BaseBillerIntegration


class ElectroCoIntegration(BaseBillerIntegration):

    def __init__(self):
        self.biller_name = "ElectroCo"

    def pay(
        self,
        service_code: str,
        amount: Decimal,
        customer_data: dict
    ) -> dict:

        # Validate payment amount
        if amount <= Decimal("0"):
            return {
                "success": False,
                "message": "Invalid payment amount"
            }

        # Validate required customer data
        if not customer_data.get("customer_number"):
            return {
                "success": False,
                "message": "Customer number is required"
            }

        # Prepare JSON request
        payload = {
            "service_code": service_code,
            "amount": str(amount),
            "customer_number": customer_data["customer_number"]
        }

        # Mock response (no real API credentials available yet)
        response = {
            "success": True,
            "biller_reference": "ECO-123456",
            "message": "Payment request accepted"
        }

        return {
            "success": response["success"],
            "biller": self.biller_name,
            "biller_reference": response["biller_reference"],
            "message": response["message"],
            "request_payload": payload
        }
