

"""Adapter between PayLink's BillerGateway and individual biller APIs."""

from decimal import Decimal
from uuid import uuid4

from app.payments.ports import BillerRefused
from app.integrations.factory import BillerIntegrationFactory

class BillerGatewayAdapter:

    def __init__(self, inquiry_amount="350.00"):
        self.inquiry_amount = Decimal(inquiry_amount)

    def inquire(self, service, fields):
        if not fields:
            raise BillerRefused("Customer information is required")

        # Mock inquiry amount until real biller inquiry is implemented.
        return self.inquiry_amount

    def pay(self, service, payment):
        try:
            integration = BillerIntegrationFactory.get_integration(
                service.biller_code
            )
        except ValueError:
            integration = None

        customer_data = dict(payment.fields)

        # Map a single catalog input field to customer_number.
        if not customer_data.get("customer_number"):
            if len(customer_data) == 1:
                customer_data["customer_number"] = next(
                    iter(customer_data.values())
                )
            else:
                raise BillerRefused("Customer number is required")

        # Generic mock for newly registered billers.
        if integration is None:
            return (
                f"{service.biller_code.upper()}-"
                f"{uuid4().hex[:12].upper()}"
            )

        result = integration.pay(
            service_code=service.service_code or service.id,
            amount=payment.amount,
            customer_data=customer_data,
        )

        if not result.get("success"):
            raise BillerRefused(
                result.get("message", "Biller refused payment")
            )

        # Save the reference because TopUpNet will finish asynchronously.
        if result.get("status") == "PENDING":
            payment.biller_reference = result.get("biller_reference")
            return None

        return result.get("biller_reference")

    def query(self, service, payment):
        # Mock billers do not provide a query endpoint yet.
        return None