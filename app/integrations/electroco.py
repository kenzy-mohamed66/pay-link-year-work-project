
from decimal import Decimal
import hashlib
import hmac
import json
from uuid import uuid4

from .base import PAID, BaseBillerIntegration


class ElectroCoIntegration(BaseBillerIntegration):

    API_VERSION = "v2"

    # Mock secret for the project demonstration only.
    # In production, this must come from secure configuration.
    SIGNING_SECRET = "paylink-electroco-mock-secret"

    def __init__(self):
        self.biller_name = "ElectroCo"

    def pay(
        self,
        service_code: str,
        amount: Decimal,
        customer_data: dict,
        payment_reference: str | None = None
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

        # Convert EGP to piasters without floating-point errors
        amount_piasters = int(amount * 100)

        # Prepare ElectroCo v2 request fields
        payload = {
            "serviceCode": service_code,
            "amountPiasters": amount_piasters,
            "customerNumber": customer_data["customer_number"]
        }

        # Create a deterministic message to sign
        canonical_payload = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":")
        )

        # Sign the request using HMAC-SHA256
        signature = hmac.new(
            self.SIGNING_SECRET.encode("utf-8"),
            canonical_payload.encode("utf-8"),
            hashlib.sha256
        ).hexdigest()

        payload["signature"] = signature

        # Mock ElectroCo v2 response
        response = {
            "success": True,
            "biller_reference": f"ECO-V2-{uuid4().hex[:12].upper()}",
            "message": "Payment request accepted"
        }

        self._remember(payment_reference, PAID, response["biller_reference"])

        return {
            "success": response["success"],
            "biller": self.biller_name,
            "biller_reference": response["biller_reference"],
            "message": response["message"],
            "api_version": self.API_VERSION,
            "request_payload": payload
        }
