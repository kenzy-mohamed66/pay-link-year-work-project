# Pattern note: Strategy (fee calculation)

Folders: `app/fees/`, tests in `tests/fees/`.

## Problem
Billers are charged in different ways (brief 2.6): a fixed fee, a percentage
with a minimum, or two tiers. New ways of charging should be easy to add.

## Code before
Commit `5b2385b`, inside `FeeService.fee_for`:

```python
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
```

## AI refactoring prompt and answer
Tool: Claude. Date: 2026-12-15.

**Prompt**

> Role: senior Python developer.
> Context: FeeService.fee_for in app/fees/service.py chooses between fixed,
> percentage and tiered fees with if/elif.
> Task: refactor to the Strategy pattern.
> Constraints: keep the public methods and tests unchanged; money stays Decimal;
> the promotion still wins over any fee rule.
> Output: the code, then the drawbacks of your design.

**Answer (summary)**
A `FeeStrategy` base class, `FixedFee`, `PercentFee` and `TieredFee`, and a
`STRATEGIES` dictionary. Each strategy also lists the rule values it needs, so
`set_rule` uses the same dictionary. Promotion and rounding stay in `FeeService`.
Drawbacks it listed: more code for very small calculations; a new fee type still
changes the rule fields, the API model, the table and the Postgres store;
`FeeRule` keeps many optional fields; the string key is only checked at run time.

## Critique
I think the Strategy version is better than the if/elif: each fee type has its
own small class, and fee_for is shorter and easier to read.
One weakness is that the fee type is still a plain string, so the type checker
cannot catch a wrong name such as "FIXD". The if/elif had the same weakness.
The risk is limited because set_rule refuses unknown types and the database
table has a CHECK on fee_type.
A bigger limit is that adding a fee type is not only a new class. If it needs
new values, FeeRule, the API model, the table and the Postgres store must
change too.
Verdict: accepted. I kept the code as the AI wrote it. My doubt is that if the
system only ever had these three rules, the if/elif would have been enough.

## Final code
See `app/fees/strategies.py` and `app/fees/service.py`.
