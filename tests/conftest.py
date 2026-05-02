import fakeredis
import pytest

from app.main import app
from app.services.payment_lock import PaymentLockService, get_payment_lock_service

_fake_redis = fakeredis.FakeRedis(decode_responses=True)


@pytest.fixture(autouse=True)
def fake_payment_lock_for_tests() -> None:
    _fake_redis.flushall()
    app.dependency_overrides[get_payment_lock_service] = lambda: PaymentLockService(_fake_redis)
    yield
    app.dependency_overrides.pop(get_payment_lock_service, None)
