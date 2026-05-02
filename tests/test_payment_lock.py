import fakeredis

from app.services.payment_lock import PaymentLockService


def test_lock_acquire_success_sets_key_with_ttl_style_nx_ex() -> None:
    r = fakeredis.FakeRedis(decode_responses=True)
    svc = PaymentLockService(r)
    token = svc.acquire("merchant-a", "idem-1")
    assert token is not None
    key = svc.lock_key("merchant-a", "idem-1")
    assert r.get(key) == token


def test_lock_acquire_fails_when_key_already_exists() -> None:
    r = fakeredis.FakeRedis(decode_responses=True)
    svc = PaymentLockService(r)
    assert svc.acquire("merchant-a", "idem-1") is not None
    assert svc.acquire("merchant-a", "idem-1") is None


def test_release_does_not_delete_when_token_mismatch() -> None:
    r = fakeredis.FakeRedis(decode_responses=True)
    svc = PaymentLockService(r)
    real = svc.acquire("m", "k")
    assert real is not None
    svc.release("m", "k", "totally-wrong-token")
    assert r.get(svc.lock_key("m", "k")) == real


def test_release_deletes_when_token_matches() -> None:
    r = fakeredis.FakeRedis(decode_responses=True)
    svc = PaymentLockService(r)
    token = svc.acquire("m", "k")
    assert token is not None
    svc.release("m", "k", token)
    assert r.get(svc.lock_key("m", "k")) is None
