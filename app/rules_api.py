from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.auth import admin
from app.wiring import audit, rules

router = APIRouter(tags=["rules"])


class NewValue(BaseModel):
    value: str


@router.get("/admin/rules")
def read_rules(actor: str = Depends(admin)):
    return rules.all()


@router.put("/admin/rules/{name}")
def change_rule(name: str, body: NewValue, actor: str = Depends(admin)):
    old = rules.all().get(name)
    try:
        rules.change(actor, name, body.value)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    audit.record(actor, "RULE_CHANGED", "rule", name, f"{old} -> {body.value}")
    return rules.all()
