from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    """之後 ORM Model 會繼承此類別。"""


engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    pool_recycle=3600,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Generator[Session, None, None]:
    """FastAPI Depends 用：每個請求一個 Session，結束後關閉。"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_mysql() -> bool:
    """連線檢查：SELECT 1。"""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def dispose_engine() -> None:
    """應用程式關閉時釋放連線池。"""
    engine.dispose()
