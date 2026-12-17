
"""TopUpNet asynchronous biller integration."""

from decimal import Decimal
from uuid import uuid4

from .base import FAILED, PAID, PENDING, BaseBillerIntegration

class TopUpNetIntegration(BaseBillerIntegration):

    def __init__(self):
        self.biller_name = "TopUpNet"

    def pay(
        self,
        service_code: str,
        amount: Decimal,
        customer_data: dict,
        payment_reference: str | None = None
    ) -> dict:

        if amount <= Decimal("0"):
            return {
                "success": False,
                "message": "Invalid payment amount"
            }

        if not customer_data.get("customer_number"):
            return {
                "success": False,
                "message": "Customer number is required"
            }

        payload = {
            "service_code": service_code,
            "amount": str(amount),
            "customer_number": customer_data["customer_number"]
        }

        # Generate a unique reference for every payment.
        response = {
            "success": True,
            "status": "PENDING",
            "biller_reference": f"TOP-{uuid4().hex[:12].upper()}",
            "message": "Payment request accepted"
        }

        self._remember(payment_reference, PENDING, response["biller_reference"])

        return {
            "success": response["success"],
            "status": response["status"],
            "biller": self.biller_name,
            "biller_reference": response["biller_reference"],
            "message": response["message"],
            "request_payload": payload
        }

    def handle_callback(self, callback_data: dict) -> dict:

        biller_reference = callback_data.get("biller_reference")

        if not biller_reference:
            return {
                "success": False,
                "message": "Missing biller reference"
            }

        callback_status = callback_data.get("status")

        if callback_status == "SUCCESS":
            self._update_by_biller_reference(biller_reference, PAID)
            return {
                "success": True,
                "status": "COMPLETED",
                "biller_reference": biller_reference
            }

        if callback_status == "FAILED":
            self._update_by_biller_reference(biller_reference, FAILED)
            return {
                "success": True,
                "status": "FAILED",
                "biller_reference": biller_reference
            }

        return {
            "success": False,
            "message": "Invalid callback status"
        }