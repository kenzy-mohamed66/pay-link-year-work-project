import asyncio
import contextlib
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.accounts.agent_api import router as agent_router
from app.accounts.api import router as accounts_router
from app.accounts.service import AccountError
from app.wallet.api import router as wallet_router
from app.catalog.api import router as catalog_router
from app.catalog.service import CatalogError, NotFound
from app.fees.api import router as fees_router
from app.notifications.api import router as notifications_router
from app.payments.api import router as payments_router
from app.payments.ports import BillerRefused
from app.payments.service import (
    IdempotencyConflict,
    PaymentNotFound,
    UnknownService,
)
from app.refunds.api import router as refunds_router
from app.refunds.service import (
    DuplicateRefund,
    NotYourPayment,
    RefundConflict,
    RefundError,
    RefundNotFound,
)
from app.reconciliation.api import router as reconciliation_router
from app.rules_api import router as rules_router
from app.wiring import notifications, payments, uses_broker


async def retry_loop():
    while True:
        await asyncio.sleep(10)
        try:  # biller re-queries, then events waiting in the outbox
            await asyncio.to_thread(payments.run_due_retries)
        except Exception:
            logging.getLogger(__name__).exception("retry run failed")
        if uses_broker:
            continue  # the notifications worker retries the messages
        try:
            await asyncio.to_thread(notifications.run_due)
        except Exception:
            logging.getLogger(__name__).exception("notification retry failed")

@contextlib.asynccontextmanager
async def lifespan(app):
    try:
        count = await asyncio.to_thread(payments.recover_stranded)
        logging.getLogger(__name__).info("recovered %s stranded payments", count)
    except Exception:
        logging.getLogger(__name__).exception("startup recovery failed")
    task = asyncio.create_task(retry_loop())
    yield
    task.cancel()


app = FastAPI(title="PayLink", version="0.2.0", lifespan=lifespan)
app.include_router(catalog_router)
app.include_router(payments_router)
app.include_router(accounts_router)
app.include_router(wallet_router)
app.include_router(agent_router)
app.include_router(rules_router)
app.include_router(refunds_router)
app.include_router(fees_router)
app.include_router(notifications_router)
app.include_router(reconciliation_router)

ERRORS = {
    NotFound: 404,
    AccountError: 400,
    CatalogError: 400,
    PaymentNotFound: 404,
    UnknownService: 404,
    IdempotencyConflict: 409,
    RefundError: 400,
    RefundNotFound: 404,
    NotYourPayment: 403,
    DuplicateRefund: 409,
    RefundConflict: 409,
    TimeoutError: 503,  # bill inquiry only; payments become UNKNOWN
    BillerRefused: 400,  # bill inquiry only; a refused payment becomes FAILED
}


def handler(code):
    def respond(request: Request, error: Exception):
        detail = "biller temporarily unavailable" if code == 503 else str(error)
        return JSONResponse({"detail": detail}, status_code=code)

    return respond


for error_type, code in ERRORS.items():
    app.add_exception_handler(error_type, handler(code))


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}
