"""Fees (FR-16): fixed, percentage and tiered rules, and one promotion."""
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

CENT = Decimal("0.01")

# The values each kind of rule needs.
NEEDS = {
    "FIXED": ("fixed_amount",),
    "PERCENT": ("percent_rate", "min_fee"),
    "TIERED": ("tier_threshold", "tier_low_fee", "tier_high_fee"),
}


class FeeError(Exception):
    pass


@dataclass(frozen=True)
class FeeRule:
    biller_code: str
    fee_type: str
    fixed_amount: Decimal | None = None
    percent_rate: Decimal | None = None  # 1.50 means 1.5 %
    min_fee: Decimal | None = None
    tier_threshold: Decimal | None = None
    tier_low_fee: Decimal | None = None
    tier_high_fee: Decimal | None = None


@dataclass(frozen=True)
class Promotion:
    """The fee is 0 for this biller from start_date to end_date, both included."""

    biller_code: str
    start_date: date
    end_date: date


# Brief section 2.6. The database gets the same values from migrations/050_fees.sql.
START_RULES = (
    FeeRule("ELECTROCO", "FIXED", fixed_amount=Decimal("2.50")),
    FeeRule("AQUACO", "FIXED", fixed_amount=Decimal("2.50")),
    FeeRule(
        "TOPUPNET", "PERCENT",
        percent_rate=Decimal("1.50"), min_fee=Decimal("1.00"),
    ),
    FeeRule(
        "NETCO", "TIERED", tier_threshold=Decimal("200.00"),
        tier_low_fee=Decimal("2.00"), tier_high_fee=Decimal("4.00"),
    ),
)

# Used for a biller that has no rule yet.
DEFAULT_RULE = FeeRule("*", "FIXED", fixed_amount=Decimal("2.50"))


class MemoryFees:
    def __init__(self):
        self._rules = {rule.biller_code: rule for rule in START_RULES}
        self._promotion = None

    def rules(self):
        return list(self._rules.values())

    def rule(self, biller_code):
        return self._rules.get(biller_code)

    def save_rule(self, rule):
        self._rules[rule.biller_code] = rule

    def promotion(self):
        return self._promotion

    def save_promotion(self, promotion):
        self._promotion = promotion

    def delete_promotion(self):
        self._promotion = None


def cairo_today():
    return datetime.now(ZoneInfo("Africa/Cairo")).date()


class FeeService:
    def __init__(self, store, today=cairo_today):
        self.store, self.today = store, today

    def fee_for(self, service, amount: Decimal) -> Decimal:
        code = service.biller_code.upper()
        promotion = self.store.promotion()
        if (
            promotion
            and promotion.biller_code == code
            and promotion.start_date <= self.today() <= promotion.end_date
        ):
            return Decimal("0.00")

        rule = self.store.rule(code) or DEFAULT_RULE
        if rule.fee_type == "FIXED":
            fee = rule.fixed_amount
        elif rule.fee_type == "PERCENT":
            fee = max(amount * rule.percent_rate / 100, rule.min_fee)
        elif rule.fee_type == "TIERED":
            if amount <= rule.tier_threshold:
                fee = rule.tier_low_fee
            else:
                fee = rule.tier_high_fee
        else:
            raise FeeError(f"unknown fee type {rule.fee_type}")
        return fee.quantize(CENT, rounding=ROUND_HALF_UP)

    def rules(self):
        return self.store.rules()

    def rule(self, biller_code):
        return self.store.rule(biller_code.upper())

    def set_rule(self, rule: FeeRule):
        if rule.fee_type not in NEEDS:
            raise FeeError(f"fee_type must be one of {sorted(NEEDS)}")
        for name in NEEDS[rule.fee_type]:
            value = getattr(rule, name)
            if value is None or value < 0:
                raise FeeError(f"{rule.fee_type} needs {name}, zero or more")
        self.store.save_rule(rule)

    def promotion(self):
        return self.store.promotion()

    def set_promotion(self, promotion: Promotion):
        if promotion.end_date < promotion.start_date:
            raise FeeError("end_date is before start_date")
        self.store.save_promotion(promotion)

    def remove_promotion(self):
        self.store.delete_promotion()
