from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.auth import staff, support
from app.wiring import accounts

router = APIRouter(tags=["accounts"])


class NewAccount(BaseModel):
    full_name: str
    phone: str


@router.post("/accounts", status_code=201)
def register(body: NewAccount):
    return accounts.register(body.full_name, body.phone)


@router.post("/admin/accounts/{user_id}/verify")
def verify(user_id: str, actor: str = Depends(staff)):
    accounts.upgrade(actor, user_id)
    return accounts.get(user_id)


@router.post("/support/accounts/{user_id}/block")
def block(user_id: str, actor: str = Depends(support)):
    accounts.block_by_support(actor, user_id)
    return {"blocked": True}


@router.post("/support/accounts/{user_id}/unblock")
def unblock(user_id: str, actor: str = Depends(support)):
    accounts.unblock(actor, user_id)
    return {"blocked": False}
