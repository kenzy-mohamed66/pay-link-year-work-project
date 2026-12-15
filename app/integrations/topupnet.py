
from decimal import Decimal
from .base import BaseBillerIntegration


class TopUpNetIntegration(BaseBillerIntegration):

    def __init__(self):
        self.biller_name = "TopUpNet"

    def pay(
        self,
        service_code: str,
        amount: Decimal,
        customer_data: dict
    ) -> dict:

        # Validate amount
        if amount <= Decimal("0"):
            return {
                "success": False,
                "message": "Invalid payment amount"
            }

        # Validate customer number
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

        # Mock asynchronous response
        response = {
            "success": True,
            "status": "PENDING",
            "biller_reference": "TOP-123456",
            "message": "Payment request accepted"
        }

        return {
            "success": response["success"],
            "status": response["status"],
            "biller": self.biller_name,
            "biller_reference": response["biller_reference"],
            "message": response["message"],
            "request_payload": payload
        }

    def handle_callback(self, callback_data: dict) -> dict:

        # Validate callback reference
        if not callback_data.get("biller_reference"):
            return {
                "success": False,
                "message": "Missing biller reference"
            }

        # Read callback status
        callback_status = callback_data.get("status")

        if callback_status == "SUCCESS":
            return {
                "success": True,
                "status": "COMPLETED",
                "biller_reference": callback_data["biller_reference"]
            }

        elif callback_status == "FAILED":
            return {
                "success": True,
                "status": "FAILED",
                "biller_reference": callback_data["biller_reference"]
            }

        return {
            "success": False,
            "message": "Invalid callback status"
        }
