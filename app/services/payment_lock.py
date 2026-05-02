from __future__ import annotations

import uuid

from redis import Redis

from app.redis_conn import get_redis

_RELEASE_LUA = """
if redis.call("GET", KEYS[1]) == ARGV[1] then
  return redis.call("DEL", KEYS[1])
else
  return 0
end
"""


class PaymentLockService:
    """同一組 merchant + idempotency 同一時間只允許一個請求進 DB，降低競態。"""

    def __init__(self, redis_client: Redis):
        self._redis = redis_client
        self._release_script = self._redis.register_script(_RELEASE_LUA)

    @staticmethod
    def lock_key(merchant_id: str, idempotency_key: str) -> str:
        return f"lock:payment:{merchant_id}:{idempotency_key}"

    def acquire(self, merchant_id: str, idempotency_key: str) -> str | None:
        key = self.lock_key(merchant_id, idempotency_key)
        token = str(uuid.uuid4())
        ok = self._redis.set(key, token, nx=True, ex=10)
        return token if ok else None

    def release(self, merchant_id: str, idempotency_key: str, token: str) -> None:
        key = self.lock_key(merchant_id, idempotency_key)
        self._release_script(keys=[key], args=[token])


def get_payment_lock_service() -> PaymentLockService:
    return PaymentLockService(get_redis())
