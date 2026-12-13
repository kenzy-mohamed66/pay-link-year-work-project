from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import agent, current_user
from app.wiring import accounts, audit, payments, wallet

router = APIRouter(tags=["wallet"])


class TopUp(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    card_number: str = Field(pattern=r"^[0-9]{16}$")


def balances(user_id):
    return {
        "available": f"{wallet.available(user_id):.2f}",
        "held": f"{wallet.held(user_id):.2f}",
    }


def customer(user_id: str = Depends(current_user)) -> str:
    accounts.get(user_id)  # the account must exist
    return user_id


@router.get("/wallet")
def read_wallet(user: str = Depends(customer)):
    return balances(user)


@router.post("/wallet/top-ups", status_code=201)
def top_up(body: TopUp, user: str = Depends(customer)):
    if accounts.is_blocked(user, datetime.now(timezone.utc)):
        raise HTTPException(403, "account blocked")
    if body.card_number.endswith("0000"):  # simulated card
        raise HTTPException(402, "card declined")
    wallet.top_up(user, body.amount)
    audit.record(user, "TOP_UP", "wallet", user, str(body.amount))
    return balances(user)


@router.get("/wallet/transactions")
def transactions(user: str = Depends(customer)):
    return [
        {
            "type": e.entry_type,
            "amount": f"{e.amount:.2f}",
            "date": e.created_at,
            "agent_id": e.agent_id,
            "status": payments.get(e.payment_id).status.value
            if e.payment_id
            else "COMPLETED",
        }
        for e in wallet.history(user)
    ]


class CashTopUp(BaseModel):
    customer_id: str
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)


@router.post("/agent/top-ups", status_code=201)
def agent_top_up(body: CashTopUp, actor: str = Depends(agent)):
    if accounts.get(actor).role != "AGENT":
        raise HTTPException(403, "agent only")
    if accounts.get(body.customer_id).role != "CUSTOMER":
        raise HTTPException(400, "not a customer account")
    if accounts.is_blocked(body.customer_id, datetime.now(timezone.utc)):
        raise HTTPException(403, "account blocked")
    wallet.top_up(body.customer_id, body.amount, agent_id=actor)
    audit.record(actor, "CASH_TOP_UP", "wallet", body.customer_id, str(body.amount))
    return balances(body.customer_id)
