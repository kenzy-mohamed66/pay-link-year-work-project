from dataclasses import asdict
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import admin
from app.fees.service import FeeError, FeeRule, Promotion
from app.wiring import audit, fees

router = APIRouter(tags=["fees"])


def money():
    return Field(default=None, ge=0, max_digits=12, decimal_places=2)


class NewRule(BaseModel):
    fee_type: str
    fixed_amount: Decimal | None = money()
    percent_rate: Decimal | None = Field(default=None, ge=0, le=100, decimal_places=2)
    min_fee: Decimal | None = money()
    tier_threshold: Decimal | None = money()
    tier_low_fee: Decimal | None = money()
    tier_high_fee: Decimal | None = money()


class NewPromotion(BaseModel):
    biller_code: str = Field(min_length=1, max_length=30)
    start_date: date
    end_date: date


def view(rule):
    """Money goes out as text, so it never becomes a float."""
    return {k: str(v) if isinstance(v, Decimal) else v for k, v in asdict(rule).items()}


@router.get("/admin/fee-rules")
def read_rules(actor: str = Depends(admin)):
    return [view(rule) for rule in fees.rules()]


@router.put("/admin/fee-rules/{biller_code}")
def change_rule(biller_code: str, body: NewRule, actor: str = Depends(admin)):
    code = biller_code.upper()
    if len(code) > 30:
        raise HTTPException(400, "biller code is too long")
    old = fees.rule(code)
    rule = FeeRule(code, **body.model_dump())
    try:
        fees.set_rule(rule)
    except FeeError as error:
        raise HTTPException(400, str(error)) from None
    audit.record(actor, "FEE_RULE_CHANGED", "fee_rule", code, f"{old} -> {rule}")
    return view(rule)


@router.get("/admin/promotion")
def read_promotion(actor: str = Depends(admin)):
    promotion = fees.promotion()
    return asdict(promotion) if promotion else None


@router.put("/admin/promotion")
def change_promotion(body: NewPromotion, actor: str = Depends(admin)):
    code = body.biller_code.upper()
    promotion = Promotion(code, body.start_date, body.end_date)
    old = fees.promotion()
    try:
        fees.set_promotion(promotion)
    except FeeError as error:
        raise HTTPException(400, str(error)) from None
    audit.record(actor, "PROMOTION_SET", "promotion", code, f"{old} -> {promotion}")
    return asdict(promotion)


@router.delete("/admin/promotion", status_code=204)
def remove_promotion(actor: str = Depends(admin)):
    old = fees.promotion()
    fees.remove_promotion()
    if old:
        audit.record(actor, "PROMOTION_REMOVED", "promotion", old.biller_code, str(old))
