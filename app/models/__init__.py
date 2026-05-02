"""ORM models：import 會註冊到 Base.metadata（給 Alembic autogenerate 用）。"""

from app.models.payment import Payment

__all__ = ["Payment"]
