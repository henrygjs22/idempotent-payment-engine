"""create webhook_events table

Revision ID: 002_create_webhook_events
Revises: 001_create_payments
Create Date: 2026-05-02

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "002_create_webhook_events"
down_revision: Union[str, Sequence[str], None] = "001_create_payments"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "webhook_events",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("provider_transaction_id", sa.String(length=128), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("payment_id", sa.BigInteger(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("processed", sa.Boolean(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["payment_id"], ["payments.id"], name="fk_webhook_events_payment_id"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "provider_transaction_id",
            "event_type",
            name="uq_webhook_provider_event",
        ),
    )


def downgrade() -> None:
    op.drop_table("webhook_events")
