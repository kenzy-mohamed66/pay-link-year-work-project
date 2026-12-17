
from decimal import Decimal
from uuid import uuid4
import xml.etree.ElementTree as ET

from .base import PAID, BaseBillerIntegration

class AquaCoIntegration(BaseBillerIntegration):

    def __init__(self):
        self.biller_name = "AquaCo"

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

        # Validate customer number
        if not customer_data.get("customer_number"):
            return {
                "success": False,
                "message": "Customer number is required"
            }

        # Create SOAP XML request
        envelope = ET.Element("Envelope")
        body = ET.SubElement(envelope, "Body")

        payment = ET.SubElement(body, "MakePayment")

        ET.SubElement(
            payment, "ServiceCode"
        ).text = service_code

        ET.SubElement(
            payment, "Amount"
        ).text = str(amount)

        ET.SubElement(
            payment, "CustomerNumber"
        ).text = customer_data["customer_number"]

        xml_payload = ET.tostring(
            envelope,
            encoding="unicode"
        )

        # Mock response (no real AquaCo API yet)
        response = {
            "success": True,
            "biller_reference": f"AQUA-{uuid4().hex[:12].upper()}",
            "message": "Payment request accepted"
        }

        self._remember(payment_reference, PAID, response["biller_reference"])

        return {
            "success": response["success"],
            "biller": self.biller_name,
            "biller_reference": response["biller_reference"],
            "message": response["message"],
            "request_payload": xml_payload
        }