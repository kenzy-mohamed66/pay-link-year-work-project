"""Strategy pattern: one class per way of calculating a fee."""
from abc import ABC, abstractmethod
from decimal import Decimal


class FeeStrategy(ABC):
    needs: tuple[str, ...]  # the rule values this strategy uses

    @abstractmethod
    def fee(self, amount: Decimal, rule) -> Decimal: ...


class FixedFee(FeeStrategy):
    needs = ("fixed_amount",)

    def fee(self, amount, rule):
        return rule.fixed_amount


class PercentFee(FeeStrategy):
    needs = ("percent_rate", "min_fee")

    def fee(self, amount, rule):
        return max(amount * rule.percent_rate / 100, rule.min_fee)


class TieredFee(FeeStrategy):
    needs = ("tier_threshold", "tier_low_fee", "tier_high_fee")

    def fee(self, amount, rule):
        if amount <= rule.tier_threshold:
            return rule.tier_low_fee
        return rule.tier_high_fee


STRATEGIES = {"FIXED": FixedFee(), "PERCENT": PercentFee(), "TIERED": TieredFee()}
