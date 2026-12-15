
from datetime import datetime

class SupportService:

    def __init__(self):
        self.payments = {}

    def add_payment(self, payment_reference: str, payment_data: dict):
        if not payment_reference:
            raise ValueError("Payment reference is required")

        self.payments[payment_reference] = {
            **payment_data,
            "payment_reference": payment_reference,
            "events": payment_data.get("events", [])
        }

    def search_payment(self, payment_reference: str) -> dict:
        payment = self.payments.get(payment_reference)

        if payment is None:
            raise ValueError("Payment not found")

        return payment.copy()

    def add_payment_event(
        self,
        payment_reference: str,
        event_name: str,
        details: str = ""
    ):
        payment = self.payments.get(payment_reference)

        if payment is None:
            raise ValueError("Payment not found")

        event = {
            "event": event_name,
            "details": details,
            "timestamp": datetime.now()
        }

        payment["events"].append(event)

        payment["events"].sort(
            key=lambda item: item["timestamp"]
        )

    def get_payment_history(self, payment_reference: str) -> list:
        payment = self.search_payment(payment_reference)

        return sorted(
            payment["events"],
            key=lambda item: item["timestamp"]
        )