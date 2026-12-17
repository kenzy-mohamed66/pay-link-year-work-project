"""NetCo: internet bills, paid through a daily batch CSV file (optional biller).

NetCo has no live API. It accepts payments into the day's batch, which
PayLink sends as one CSV file. So:

- there is no bill inquiry: the customer enters the amount (US-8),
- a payment accepted into the batch counts as paid, with a NetCo reference,
- NetCo's settlement file later confirms it through reconciliation, which
  flags any batch line NetCo did not settle.
"""

import csv
import io
from decimal import Decimal
from uuid import uuid4

from .base import PAID, BaseBillerIntegration

BATCH_COLUMNS = ["payment_reference", "biller_reference", "service_code",
                 "customer_number", "amount"]


class NetCoIntegration(BaseBillerIntegration):

    supports_inquiry = False
    _batch = []  # today's lines, shared like the records

    def __init__(self):
        self.biller_name = "NetCo"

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

        line = {
            "payment_reference": payment_reference or "",
            "biller_reference": f"NET-{uuid4().hex[:12].upper()}",
            "service_code": service_code,
            "customer_number": customer_data["customer_number"],
            "amount": f"{amount:.2f}",
        }
        with self._records_lock:
            self._batch.append(line)
        self._remember(payment_reference, PAID, line["biller_reference"])

        return {
            "success": True,
            "status": "QUEUED",
            "biller": self.biller_name,
            "biller_reference": line["biller_reference"],
            "message": "Payment accepted into the daily batch",
            "request_payload": line
        }

    @classmethod
    def batch_csv(cls) -> str:
        """Today's batch as the CSV file sent to NetCo."""
        with cls._records_lock:
            return _to_csv(cls._batch)

    @classmethod
    def close_batch(cls) -> str:
        """Send today's batch: returns its CSV and starts an empty one."""
        with cls._records_lock:
            content = _to_csv(cls._batch)
            cls._batch.clear()
        return content

    @classmethod
    def forget_all(cls):
        super().forget_all()
        with cls._records_lock:
            cls._batch.clear()


def _to_csv(lines):
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=BATCH_COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(lines)
    return out.getvalue()
