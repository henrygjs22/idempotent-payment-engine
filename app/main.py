from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.database import check_mysql, dispose_engine
from app.db.database import get_db
from app.models.ledger_entry import (
    ACCOUNT_MERCHANT_PENDING,
    ACCOUNT_PLATFORM_CASH,
    LedgerDirection,
    LedgerEntry,
)
from app.models.payment import Payment, PaymentStatus
from app.models.webhook_event import WebhookEvent
from app.redis_conn import check_redis, close_redis
from app.schemas.ledger import LedgerEntryResponse
from app.schemas.payment import PaymentCreate, PaymentResponse
from app.schemas.webhook import PaymentProviderWebhookRequest, PaymentProviderWebhookResponse
from app.services.payment_lock import PaymentLockService, get_payment_lock_service


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield
    close_redis()
    dispose_engine()


app = FastAPI(
    title="idempotent-payment-engine",
    description="Transaction-safe payment backend (step 1: wiring)",
    lifespan=lifespan,
)


@app.get("/health")
async def health():
    mysql_ok = check_mysql()
    redis_ok = check_redis()
    healthy = mysql_ok and redis_ok
    body = {
        "status": "healthy" if healthy else "unhealthy",
        "checks": {"mysql": mysql_ok, "redis": redis_ok},
    }
    return JSONResponse(status_code=200 if healthy else 503, content=body)


def _to_payment_response(payment: Payment) -> PaymentResponse:
    return PaymentResponse(
        payment_id=payment.id,
        merchant_id=payment.merchant_id,
        amount=payment.amount,
        currency=payment.currency,
        status=payment.status.value,
        created_at=payment.created_at,
    )


@app.post("/payments", response_model=PaymentResponse)
def create_payment(
    payload: PaymentCreate,
    db: Session = Depends(get_db),
    payment_lock: PaymentLockService = Depends(get_payment_lock_service),
) -> PaymentResponse:
    token = payment_lock.acquire(payload.merchant_id, payload.idempotency_key)
    if token is None:
        raise HTTPException(status_code=423, detail="payment is being processed")

    stmt = select(Payment).where(
        Payment.merchant_id == payload.merchant_id,
        Payment.idempotency_key == payload.idempotency_key,
    )

    try:
        existing = db.execute(stmt).scalar_one_or_none()

        if existing is not None:
            if existing.amount != payload.amount or existing.currency != payload.currency:
                raise HTTPException(
                    status_code=409,
                    detail="idempotency_key already used with different amount or currency",
                )
            return _to_payment_response(existing)

        payment = Payment(
            merchant_id=payload.merchant_id,
            idempotency_key=payload.idempotency_key,
            amount=payload.amount,
            currency=payload.currency,
            status=PaymentStatus.PENDING,
        )
        db.add(payment)

        try:
            db.commit()
            db.refresh(payment)
            return _to_payment_response(payment)
        except IntegrityError:
            # race condition：Unique + Redis lock 仍無法 100% 避免時，DB 仍是真相來源
            db.rollback()
            existing = db.execute(stmt).scalar_one_or_none()
            if existing is None:
                raise HTTPException(status_code=500, detail="payment creation failed unexpectedly")
            if existing.amount != payload.amount or existing.currency != payload.currency:
                raise HTTPException(
                    status_code=409,
                    detail="idempotency_key already used with different amount or currency",
                )
            return _to_payment_response(existing)
    finally:
        payment_lock.release(payload.merchant_id, payload.idempotency_key, token)


@app.get("/payments/{payment_id}", response_model=PaymentResponse)
def get_payment(payment_id: int, db: Session = Depends(get_db)) -> PaymentResponse:
    payment = db.get(Payment, payment_id)
    if payment is None:
        raise HTTPException(status_code=404, detail="payment not found")
    return _to_payment_response(payment)


def _to_ledger_entry_response(entry: LedgerEntry) -> LedgerEntryResponse:
    return LedgerEntryResponse(
        id=entry.id,
        payment_id=entry.payment_id,
        account=entry.account,
        direction=entry.direction.value,
        amount=entry.amount,
        currency=entry.currency,
        created_at=entry.created_at,
    )


@app.get("/payments/{payment_id}/ledger", response_model=list[LedgerEntryResponse])
def get_payment_ledger(payment_id: int, db: Session = Depends(get_db)) -> list[LedgerEntryResponse]:
    if db.get(Payment, payment_id) is None:
        raise HTTPException(status_code=404, detail="payment not found")
    rows = db.execute(
        select(LedgerEntry).where(LedgerEntry.payment_id == payment_id).order_by(LedgerEntry.id)
    ).scalars().all()
    return [_to_ledger_entry_response(r) for r in rows]


@app.post("/webhooks/payment-provider", response_model=PaymentProviderWebhookResponse)
def payment_provider_webhook(
    payload: PaymentProviderWebhookRequest,
    db: Session = Depends(get_db),
) -> PaymentProviderWebhookResponse:
    dup_stmt = select(WebhookEvent).where(
        WebhookEvent.provider_transaction_id == payload.provider_transaction_id,
        WebhookEvent.event_type == payload.event_type,
    )
    if db.execute(dup_stmt).scalar_one_or_none() is not None:
        return PaymentProviderWebhookResponse(processed=False, reason="duplicate webhook event")

    payment = db.execute(
        select(Payment).where(Payment.id == payload.payment_id).with_for_update()
    ).scalar_one_or_none()
    if payment is None:
        db.rollback()
        raise HTTPException(status_code=404, detail="payment not found")

    if payload.event_type == "payment.succeeded":
        payment.status = PaymentStatus.SUCCESS
    else:
        payment.status = PaymentStatus.FAILED

    db.add(
        WebhookEvent(
            provider_transaction_id=payload.provider_transaction_id,
            event_type=payload.event_type,
            payment_id=payload.payment_id,
            payload=payload.model_dump(mode="json"),
            processed=True,
        )
    )

    if payload.event_type == "payment.succeeded":
        ledger_n = db.scalar(
            select(func.count()).select_from(LedgerEntry).where(LedgerEntry.payment_id == payment.id)
        )
        if ledger_n == 0:
            db.add(
                LedgerEntry(
                    payment_id=payment.id,
                    account=ACCOUNT_MERCHANT_PENDING,
                    direction=LedgerDirection.CREDIT,
                    amount=payment.amount,
                    currency=payment.currency,
                )
            )
            db.add(
                LedgerEntry(
                    payment_id=payment.id,
                    account=ACCOUNT_PLATFORM_CASH,
                    direction=LedgerDirection.DEBIT,
                    amount=payment.amount,
                    currency=payment.currency,
                )
            )

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return PaymentProviderWebhookResponse(processed=False, reason="duplicate webhook event")

    return PaymentProviderWebhookResponse(processed=True)
