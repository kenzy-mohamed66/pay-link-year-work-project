from decimal import Decimal

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from app.auth import current_user
from app.payments.service import PayRequest
from app.wiring import payments

router = APIRouter(tags=["payments"])


class Inquiry(BaseModel):
    service_id: str
    fields: dict[str, str]


class NewPayment(Inquiry):
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)


def view(payment):
    status = payment.status.value
    messages = {
        "UNKNOWN": "your payment is being processed",
        "SENT_TO_BILLER": "your payment is being processed",
    }
    return {
        "id": payment.id,
        "reference": payment.reference,
        "status": status,
        "amount": str(payment.amount),
        "fee": str(payment.fee),
        "total": str(payment.total),
        "failure_reason": payment.failure_reason,
        "message": messages.get(status),
    }


def own_payment(payment_id: str, user: str = Depends(current_user)):
    payment = payments.get(payment_id)
    if payment.customer_id != user:
        raise HTTPException(404, "payment not found")
    return payment


@router.post("/bills/inquiry")
def inquire(body: Inquiry):
    quote = payments.inquire(body.service_id, body.fields)
    return {
        "amount": str(quote.amount),
        "fee": str(quote.fee),
        "total": str(quote.total),
    }


@router.post("/payments", status_code=201)
def pay(
    body: NewPayment,
    user: str = Depends(current_user),
    idempotency_key: str = Header(min_length=1, max_length=64),
):
    request = PayRequest(
        customer_id=user,
        idempotency_key=idempotency_key,
        **body.model_dump(),
    )
    return view(payments.pay(request))


@router.get("/payments/{payment_id}")
def get_payment(payment=Depends(own_payment)):
    return view(payment)


@router.get("/payments/{payment_id}/history")
def history(payment=Depends(own_payment)):
    return [
        {"from": old, "to": new, "reason": reason, "at": at}
        for old, new, reason, at in payment.history
    ]
