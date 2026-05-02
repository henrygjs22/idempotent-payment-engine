import enum
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, Enum as SAEnum, ForeignKey, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base

ACCOUNT_MERCHANT_PENDING = "merchant_pending"
ACCOUNT_PLATFORM_CASH = "platform_cash"


class LedgerDirection(str, enum.Enum):
    CREDIT = "CREDIT"
    DEBIT = "DEBIT"


class LedgerEntry(Base):
    """簡化複式分錄：同一筆付款對應多列（借／貸）。"""

    __tablename__ = "ledger_entries"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    payment_id: Mapped[int] = mapped_column(ForeignKey("payments.id"), nullable=False, index=True)
    account: Mapped[str] = mapped_column(String(64), nullable=False)
    direction: Mapped[LedgerDirection] = mapped_column(
        SAEnum(LedgerDirection, values_callable=lambda x: [e.value for e in x], native_enum=False, length=10),
        nullable=False,
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
