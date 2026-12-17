from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import staff
from app.reconciliation.service import ReconciliationError
from app.wiring import reconciliation

router = APIRouter(tags=["reconciliation"])


class Upload(BaseModel):
    biller_code: str = Field(min_length=1, max_length=30)
    file_date: date
    content: str = Field(min_length=1, max_length=1_000_000)  # the CSV text


def item_view(item):
    return {
        "id": item.id,
        "reference": item.reference,
        "biller_amount": str(item.biller_amount) if item.biller_amount else None,
        "paylink_status": item.paylink_status,
        "result": item.result,
        "note": item.note,
        "reviewed": item.reviewed,
    }


def view(file):
    return {
        "id": file.id,
        "biller_code": file.biller_code,
        "file_date": file.file_date,
        "uploaded_by": file.uploaded_by,
        "uploaded_at": file.uploaded_at,
        "summary": file.summary(),
        "needs_review": file.needs_review(),
        "items": [item_view(i) for i in file.items],
    }


def refuse(error, code):
    return HTTPException(code, str(error))


@router.post("/support/reconciliation", status_code=201)
def upload(body: Upload, actor: str = Depends(staff)):
    try:
        file = reconciliation.reconcile(
            actor, body.biller_code, body.file_date, body.content
        )
    except ReconciliationError as error:
        raise refuse(error, 400) from None
    return view(file)


@router.get("/support/reconciliation")
def list_reports(actor: str = Depends(staff)):
    return [{k: v for k, v in view(f).items() if k != "items"} for f in reconciliation.files()]


@router.get("/support/reconciliation/{file_id}")
def read_report(file_id: str, actor: str = Depends(staff)):
    try:
        return view(reconciliation.get(file_id))
    except ReconciliationError as error:
        raise refuse(error, 404) from None


@router.post("/support/reconciliation/items/{item_id}/review")
def review_item(item_id: str, actor: str = Depends(staff)):
    try:
        return item_view(reconciliation.review(actor, item_id))
    except ReconciliationError as error:
        raise refuse(error, 404) from None
