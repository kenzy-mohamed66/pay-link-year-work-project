"""Business rules (brief 2.6). Each can be changed by an environment variable."""
import os
from dataclasses import dataclass, fields
from decimal import Decimal


@dataclass(frozen=True)
class Rules:
    basic_daily_limit: Decimal = Decimal("5000")
    verified_daily_limit: Decimal = Decimal("30000")
    velocity_max: int = 5
    velocity_seconds: int = 60
    block_minutes: int = 10
    commission_rate: Decimal = Decimal("0.40")


def load_rules(env=os.environ) -> Rules:
    values = {}
    for rule in fields(Rules):
        raw = env.get(rule.name.upper())
        if raw is not None:
            value = type(rule.default)(raw)
            if value < 0:
                raise ValueError(f"{rule.name} cannot be negative")
            values[rule.name] = value
    return Rules(**values)
