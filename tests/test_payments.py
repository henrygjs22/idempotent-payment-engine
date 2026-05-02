import uuid

from fastapi.testclient import TestClient

from app.main import app
from app.services.payment_lock import get_payment_lock_service


def test_create_payment_and_idempotent_replay(client: TestClient) -> None:
    payload = {
        "merchant_id": "m1",
        "amount": "100.00",
        "currency": "TWD",
        "idempotency_key": "idem-key-1",
    }
    r1 = client.post("/payments", json=payload)
    assert r1.status_code == 200
    p1 = r1.json()

    r2 = client.post("/payments", json=payload)
    assert r2.status_code == 200
    p2 = r2.json()

    assert p1["payment_id"] == p2["payment_id"]
    assert p1["status"] == "PENDING"


def test_reuse_same_idempotency_key_but_different_amount_returns_409(client: TestClient) -> None:
    first = {
        "merchant_id": "m2",
        "amount": "100.00",
        "currency": "TWD",
        "idempotency_key": "idem-key-2",
    }
    second = {
        "merchant_id": "m2",
        "amount": "200.00",
        "currency": "TWD",
        "idempotency_key": "idem-key-2",
    }
    assert client.post("/payments", json=first).status_code == 200
    conflict = client.post("/payments", json=second)
    assert conflict.status_code == 409


def test_get_payment_by_id(client: TestClient) -> None:
    payload = {
        "merchant_id": "m3",
        "amount": "123.45",
        "currency": "TWD",
        "idempotency_key": "idem-key-3",
    }
    created = client.post("/payments", json=payload)
    payment_id = created.json()["payment_id"]

    got = client.get(f"/payments/{payment_id}")
    assert got.status_code == 200
    data = got.json()
    assert data["payment_id"] == payment_id
    assert data["merchant_id"] == "m3"


def test_get_payment_not_found(client: TestClient) -> None:
    response = client.get("/payments/999999")
    assert response.status_code == 404


class _BusyPaymentLockService:
    """模擬鎖已被別人搶走：acquire 永遠失敗。"""

    def acquire(self, merchant_id: str, idempotency_key: str):
        return None

    def release(self, merchant_id: str, idempotency_key: str, token: str) -> None:
        pass


def test_post_payments_returns_423_when_lock_cannot_be_acquired(client: TestClient) -> None:
    app.dependency_overrides[get_payment_lock_service] = lambda: _BusyPaymentLockService()
    payload = {
        "merchant_id": "m-busy",
        "amount": "1.00",
        "currency": "TWD",
        "idempotency_key": f"busy-{uuid.uuid4()}",
    }
    resp = client.post("/payments", json=payload)
    assert resp.status_code == 423
    assert resp.json()["detail"] == "payment is being processed"
