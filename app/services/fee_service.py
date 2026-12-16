
from datetime import date
from decimal import Decimal

class FeeService:

    def __init__(
        self,
        promo_biller: str = None,
        promo_start_date: date = None,
        promo_end_date: date = None
    ):
        self.promo_biller = (
            promo_biller.strip().lower() if promo_biller else None
        )
        self.promo_start_date = promo_start_date
        self.promo_end_date = promo_end_date

        # Promotion settings must be provided together
        if self.promo_biller:
            if not promo_start_date or not promo_end_date:
                raise ValueError("Promotion dates are required")

            if promo_start_date > promo_end_date:
                raise ValueError("Invalid promotion dates")

    def calculate_fee(
        self,
        biller_name: str,
        amount: Decimal,
        today: date = None
    ) -> Decimal:

        if amount <= Decimal("0"):
            raise ValueError("Payment amount must be positive")

        biller = biller_name.strip().lower()
        current_date = today or date.today()

        # Check if promotion is active
        if (
            self.promo_biller == biller
            and self.promo_start_date <= current_date <= self.promo_end_date
        ):
            return Decimal("0.00")

        # Electricity and Water: Fixed fee
        if biller in ["electroco", "aquaco"]:
            return Decimal("2.50")

        # Mobile Top-up: 1.5%, minimum 1 EGP
        elif biller == "topupnet":
            percentage_fee = amount * Decimal("0.015")
            return max(percentage_fee, Decimal("1.00"))

        # Internet: Tiered fee
        elif biller == "netco":
            if amount <= Decimal("200"):
                return Decimal("2.00")
            return Decimal("4.00")

        else:
            raise ValueError(f"Unsupported biller: {biller_name}")