from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class PaymentCreate(BaseModel):
    merchant_id: str = Field(min_length=1, max_length=64)
    amount: Decimal = Field(gt=0)
    currency: str = Field(default="TWD", min_length=3, max_length=3)
    idempotency_key: str = Field(min_length=1, max_length=128)


class PaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    payment_id: int
    merchant_id: str
    amount: Decimal
    currency: str
    status: str
    created_at: datetime
