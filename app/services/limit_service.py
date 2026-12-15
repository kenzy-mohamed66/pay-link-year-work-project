
from decimal import Decimal

class LimitService:

    BASIC_DAILY_LIMIT = Decimal("5000")
    VERIFIED_DAILY_LIMIT = Decimal("30000")

    MIN_PAYMENT = Decimal("5")
    MAX_PAYMENT = Decimal("10000")

    def validate_payment(
        self,
        amount: Decimal,
        daily_total: Decimal,
        verification_level: str
    ) -> bool:

        if amount <= Decimal("0"):
            raise ValueError("Payment amount must be positive")

        if amount < self.MIN_PAYMENT:
            raise ValueError("Payment is below the minimum limit of 5 EGP")

        if amount > self.MAX_PAYMENT:
            raise ValueError("Payment exceeds the maximum single payment limit of 10000 EGP")

        if daily_total < Decimal("0"):
            raise ValueError("Daily total cannot be negative")

        level = verification_level.strip().upper()

        if level == "BASIC":
            daily_limit = self.BASIC_DAILY_LIMIT

        elif level == "VERIFIED":
            daily_limit = self.VERIFIED_DAILY_LIMIT

        else:
            raise ValueError("Invalid verification level")

        if daily_total + amount > daily_limit:
            raise ValueError("Daily payment limit exceeded")

        return True