from collections.abc import Generator

import app.models  # noqa: F401 — 註冊 Payment / WebhookEvent 到 metadata

import fakeredis
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.database import Base, get_db
from app.main import app
from app.services.payment_lock import PaymentLockService, get_payment_lock_service

_engine = create_engine(
    "sqlite+pysqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=_engine)
Base.metadata.create_all(bind=_engine)


@pytest.fixture(autouse=True)
def clean_test_database() -> Generator[None, None, None]:
    """每個測試前清空 ORM 表，避免共用 in-memory DB 時測試互相污染。"""
    with _engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(table.delete())
    yield


def override_get_db() -> Generator[Session, None, None]:
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db

_fake_redis = fakeredis.FakeRedis(decode_responses=True)


@pytest.fixture(autouse=True)
def fake_payment_lock_for_tests() -> None:
    _fake_redis.flushall()
    app.dependency_overrides[get_payment_lock_service] = lambda: PaymentLockService(_fake_redis)
    yield
    app.dependency_overrides.pop(get_payment_lock_service, None)


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture
def db_session() -> Generator[Session, None, None]:
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()
