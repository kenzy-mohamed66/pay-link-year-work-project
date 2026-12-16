from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.auth import current_user, support
from app.wiring import refunds

router = APIRouter(tags=["refunds"])


class Reason(BaseModel):
    reason: str = Field(min_length=1, max_length=255)


def view(item):
    return {
        "id": item.id,
        "payment_id": item.payment_id,
        "amount": str(item.amount),
        "reason": item.reason,
        "status": item.status,
        "decision_reason": item.decision_reason,
        "requested_at": item.requested_at,
        "decided_at": item.decided_at,
    }


@router.post("/payments/{payment_id}/refund-requests", status_code=201)
def request_refund(payment_id: str, body: Reason, user: str = Depends(current_user)):
    return view(refunds.request(user, payment_id, body.reason))


@router.get("/refunds")
def my_refunds(user: str = Depends(current_user)):
    return [view(item) for item in refunds.mine(user)]


@router.get("/support/refunds")
def waiting(status: str = "PENDING", actor: str = Depends(support)):
    return [view(item) for item in refunds.waiting(status)]


@router.post("/support/refunds/{request_id}/approve")
def approve(request_id: str, actor: str = Depends(support)):
    return view(refunds.approve(actor, request_id))


@router.post("/support/refunds/{request_id}/reject")
def reject(request_id: str, body: Reason, actor: str = Depends(support)):
    return view(refunds.reject(actor, request_id, body.reason))
