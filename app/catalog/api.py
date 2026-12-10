from dataclasses import asdict
from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.auth import admin
from app.wiring import catalog

router = APIRouter(tags=["catalog"])
Money = Field(gt=0, max_digits=12, decimal_places=2)


class NewBiller(BaseModel):
    code: str = Field(min_length=1, max_length=30)
    name: str = Field(min_length=1, max_length=100)
    protocol: str


class BillerChange(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    is_active: bool | None = None


class NewService(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    min_amount: Decimal = Money
    max_amount: Decimal = Money
    input_fields: list[str]


class ServiceChange(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    min_amount: Decimal | None = Field(default=None, gt=0, decimal_places=2)
    max_amount: Decimal | None = Field(default=None, gt=0, decimal_places=2)
    is_active: bool | None = None


@router.get("/catalog/billers")
def list_billers():
    return [
        {**asdict(biller), "services": [asdict(s) for s in services]}
        for biller, services in catalog.active()
    ]


@router.post("/admin/billers", status_code=201)
def add_biller(body: NewBiller, actor: str = Depends(admin)):
    return asdict(catalog.add_biller(actor, **body.model_dump()))


@router.patch("/admin/billers/{biller_id}")
def edit_biller(biller_id: str, body: BillerChange, actor: str = Depends(admin)):
    changes = body.model_dump(exclude_none=True)
    return asdict(catalog.edit_biller(actor, biller_id, **changes))


@router.delete("/admin/billers/{biller_id}")
def disable_biller(biller_id: str, actor: str = Depends(admin)):
    return asdict(catalog.edit_biller(actor, biller_id, is_active=False))


@router.post("/admin/billers/{biller_id}/services", status_code=201)
def add_service(biller_id: str, body: NewService, actor: str = Depends(admin)):
    return asdict(catalog.add_service(actor, biller_id, **body.model_dump()))


@router.patch("/admin/services/{service_id}")
def edit_service(service_id: str, body: ServiceChange, actor: str = Depends(admin)):
    changes = body.model_dump(exclude_none=True)
    return asdict(catalog.edit_service(actor, service_id, **changes))


@router.delete("/admin/services/{service_id}")
def disable_service(service_id: str, actor: str = Depends(admin)):
    return asdict(catalog.edit_service(actor, service_id, is_active=False))
