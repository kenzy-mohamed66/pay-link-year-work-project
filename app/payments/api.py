
from decimal import Decimal

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from app.auth import current_user
from app.integrations.topupnet import TopUpNetIntegration
from app.payments.model import Status
from app.payments.service import PayRequest
from app.wiring import payments

router = APIRouter(tags=["payments"])

class Inquiry(BaseModel):
    service_id: str
    fields: dict[str, str]

class NewPayment(Inquiry):
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)

class TopUpNetCallback(BaseModel):
    biller_reference: str = Field(min_length=1)
    status: str = Field(min_length=1)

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

@router.post("/billers/topupnet/callback")
def topupnet_callback(body: TopUpNetCallback):
    # Validate the callback using the TopUpNet integration.
    result = TopUpNetIntegration().handle_callback(body.model_dump())

    if not result["success"]:
        raise HTTPException(
            status_code=400,
            detail=result.get("message", "Invalid callback")
        )

    # Find the payment associated with this unique biller reference.
    payment = next(
        (
            item
            for item in payments.payments.all()
            if item.biller_reference == body.biller_reference
        ),
        None
    )

    if payment is None:
        raise HTTPException(
            status_code=404,
            detail="Payment not found for this biller reference"
        )

    # Make sure this payment actually belongs to TopUpNet.
    service = payments.catalog(payment.service_id)

    if service is None or service.biller_code.strip().lower() != "topupnet":
        raise HTTPException(
            status_code=400,
            detail="Payment does not belong to TopUpNet"
        )

    paid = result["status"] == "COMPLETED"

    # Lock the payment to prevent two callbacks settling it simultaneously.
    with payments.payments.lock(payment.id):
        current = payments.get(payment.id)

        # Same callback received again: do not settle twice.
        if current.status is Status.COMPLETED:
            if paid:
                return {
                    "success": True,
                    "status": current.status.value,
                    "duplicate": True
                }

            raise HTTPException(
                status_code=409,
                detail="Payment was already completed"
            )

        if current.status is Status.REFUNDED:
            if not paid:
                return {
                    "success": True,
                    "status": current.status.value,
                    "duplicate": True
                }

            raise HTTPException(
                status_code=409,
                detail="Payment was already refunded"
            )

        if current.status not in (Status.SENT_TO_BILLER, Status.UNKNOWN):
            raise HTTPException(
                status_code=409,
                detail=f"Payment cannot accept a callback in {current.status.value} state"
            )

        updated = payments.resolve(
            payment_id=current.id,
            paid=paid,
            reason="TopUpNet callback",
            biller_reference=body.biller_reference
        )

    return {
        "success": True,
        "status": updated.status.value,
        "duplicate": False,
        "biller_reference": body.biller_reference
    }
