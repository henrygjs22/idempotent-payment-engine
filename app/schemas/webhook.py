from typing import Literal

from pydantic import BaseModel, Field


class PaymentProviderWebhookRequest(BaseModel):
    provider_transaction_id: str = Field(min_length=1, max_length=128)
    payment_id: int = Field(gt=0)
    event_type: Literal["payment.succeeded", "payment.failed"]


class PaymentProviderWebhookResponse(BaseModel):
    processed: bool
    reason: str | None = None
