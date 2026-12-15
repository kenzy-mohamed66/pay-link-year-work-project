from fastapi import APIRouter, Depends

from app.auth import current_user, staff
from app.wiring import notifications

router = APIRouter(tags=["notifications"])


def view(n):
    return {
        "id": n.id,
        "payment_id": n.payment_id,
        "channel": n.channel,
        "template_code": n.template_code,
        "message": n.message,
        "status": n.status,
        "attempts": n.attempts,
        "last_attempt_at": n.last_attempt_at,
    }


@router.get("/notifications")
def my_notifications(user: str = Depends(current_user)):
    return [view(n) for n in notifications.for_user(user)]


@router.get("/support/payments/{payment_id}/notifications")
def payment_notifications(payment_id: str, actor: str = Depends(staff)):
    return [view(n) for n in notifications.for_payment(payment_id)]
