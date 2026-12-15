"""Business rules (brief 2.6). Each can be changed by an environment variable."""
import os
from dataclasses import dataclass, fields
from decimal import Decimal, InvalidOperation


@dataclass(frozen=True)
class Rules:
    basic_daily_limit: Decimal = Decimal("5000")
    verified_daily_limit: Decimal = Decimal("30000")
    velocity_max: int = 5
    velocity_seconds: int = 60
    block_minutes: int = 10
    commission_rate: Decimal = Decimal("0.40")


def parse_rule(name, raw):
    defaults = {rule.name: rule.default for rule in fields(Rules)}
    if name not in defaults:
        raise ValueError(f"unknown rule {name}")
    try:
        value = type(defaults[name])(raw)
        valid = Decimal(value).is_finite() and value >= 0
    except InvalidOperation:
        valid = False
    if not valid or (name == "commission_rate" and value > 1):
        raise ValueError(f"invalid value for {name}")
    return value


def load_rules(env=os.environ) -> Rules:
    values = {
        rule.name: parse_rule(rule.name, env[rule.name.upper()])
        for rule in fields(Rules)
        if rule.name.upper() in env
    }
    return Rules(**values)


class LiveRules:
    """The start-up rules, with an admin's later changes on top (FR-24)."""

    def __init__(self, start: Rules, store):
        self._start, self._store = start, store

    def __getattr__(self, name):
        default = getattr(self._start, name)
        raw = self._store.read(name)
        return default if raw is None else parse_rule(name, raw)

    def change(self, actor, name, raw):
        parse_rule(name, raw)  # refuse bad values before saving
        self._store.write(name, raw, actor)

    def all(self):
        return {rule.name: str(getattr(self, rule.name)) for rule in fields(Rules)}


class MemorySettings:
    def __init__(self):
        self._values = {}

    def read(self, name):
        return self._values.get(name)

    def write(self, name, value, actor):
        self._values[name] = value
