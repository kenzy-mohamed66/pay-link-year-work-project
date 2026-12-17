"""Adapter between PayLink's BillerGateway and individual biller APIs."""

import os
import time
from decimal import Decimal
from uuid import uuid4

from app.payments.ports import BillerRefused
from app.integrations.base import FAILED, PAID
from app.integrations.factory import BillerIntegrationFactory


def _integration(service):
    try:
        return BillerIntegrationFactory.get_integration(service.biller_code)
    except ValueError:
        return None  # a newly registered biller without an integration yet


def _simulated_delay(service):
    """Demo only: <CODE>_DELAY_SECONDS makes that mock biller slow.

    ELECTROCO_DELAY_SECONDS=12 shows US-20: the 10 s timeout makes the
    payment Unknown, the biller still records it, and the re-query after
    one minute completes it.
    """
    seconds = os.getenv(f"{service.biller_code.strip().upper()}_DELAY_SECONDS")
    if seconds:
        time.sleep(float(seconds))


class BillerGatewayAdapter:

    def __init__(self, inquiry_amount="350.00"):
        self.inquiry_amount = Decimal(inquiry_amount)

    def inquire(self, service, fields):
        integration = _integration(service)
        if integration is not None and not integration.supports_inquiry:
            raise BillerRefused(
                f"{integration.biller_name} has no live bill inquiry: enter the "
                "amount manually; the payment is processed in the daily batch"
            )

        if not fields:
            raise BillerRefused("Customer information is required")

        # Mock inquiry amount until real biller inquiry is implemented.
        return self.inquiry_amount

    def pay(self, service, payment):
        integration = _integration(service)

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

        _simulated_delay(service)

        result = integration.pay(
            service_code=service.service_code or service.id,
            amount=payment.amount,
            customer_data=customer_data,
            payment_reference=payment.reference,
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
        """Ask the biller what happened to a payment (FR-13 re-query).

        True = paid, False = the biller refused it, None = no answer yet.
        A payment the biller has no record of stays None: it may still be on
        its way, and an Unknown payment is never released on a guess (US-22).
        Reconciliation settles it if the retries run out.
        """
        integration = _integration(service)
        if integration is None:
            return None

        answer = integration.query(payment.reference)
        if not answer.get("found"):
            return None

        if answer.get("biller_reference") and not payment.biller_reference:
            payment.biller_reference = answer["biller_reference"]

        if answer["status"] == PAID:
            return True
        if answer["status"] == FAILED:
            return False
        return None
