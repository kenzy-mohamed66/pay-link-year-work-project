"""FR-17: an agent pays a bill from a customer's wallet. The customer allows it
with a short-lived code, so the agent never sees the customer's password."""
from fastapi import APIRouter, Depends, Header, HTTPException

from app.auth import agent, current_user
from app.payments.api import NewPayment, view
from app.payments.service import PayRequest
from app.security import make_token, read_token
from app.wiring import accounts, payments, wallet

router = APIRouter(tags=["agents"])


class AgentPayment(NewPayment):
    customer_code: str


@router.post("/wallet/agent-code", status_code=201)
def agent_code(user: str = Depends(current_user)):
    accounts.get(user)
    return {"code": make_token(user, "agent-payment", 300)}


@router.post("/agent/payments", status_code=201)
def agent_payment(
    body: AgentPayment,
    actor: str = Depends(agent),
    idempotency_key: str = Header(min_length=1, max_length=64),
):
    customer = read_token(body.customer_code, "agent-payment")
    if customer is None:
        raise HTTPException(401, "customer code is wrong or expired")
    request = PayRequest(
        customer_id=customer,
        agent_id=actor,
        idempotency_key=idempotency_key,
        **body.model_dump(exclude={"customer_code"}),
    )
    return view(payments.pay(request))


@router.get("/agent/wallet")
def agent_wallet(actor: str = Depends(agent)):
    return {"available": f"{wallet.available(actor):.2f}"}
