from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import admin, staff, support
from app.security import make_token
from app.wiring import accounts, audit

router = APIRouter(tags=["accounts"])


class NewAccount(BaseModel):
    full_name: str
    phone: str
    password: str = Field(min_length=8, max_length=128)


class Login(BaseModel):
    phone: str
    password: str = Field(max_length=128)


class NewStaff(NewAccount):
    role: Literal["ADMIN", "SUPPORT"]


def create(body: NewAccount, role="CUSTOMER"):
    user = accounts.register(body.full_name, body.phone, role=role)
    accounts.set_password(user.id, body.password)
    return user


@router.post("/accounts", status_code=201)
def register(body: NewAccount):
    return create(body)


@router.post("/auth/login")
def login(body: Login):
    user = accounts.authenticate(body.phone, body.password)
    if user is None:
        raise HTTPException(401, "wrong phone number or password")
    return {"token": make_token(user.id, "login", 8 * 3600)}


@router.post("/admin/staff", status_code=201)
def add_staff(body: NewStaff, actor: str = Depends(admin)):
    user = create(body, body.role)
    audit.record(actor, "STAFF_ADDED", "user", user.id, body.role)
    return user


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


@router.post("/admin/agents", status_code=201)
def add_agent(body: NewAccount, actor: str = Depends(admin)):
    user = create(body, "AGENT")
    audit.record(actor, "AGENT_ADDED", "user", user.id)
    return user
