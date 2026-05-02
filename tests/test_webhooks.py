import uuid

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.webhook_event import WebhookEvent


def _create_pending_payment(client: TestClient) -> int:
    r = client.post(
        "/payments",
        json={
            "merchant_id": "mw",
            "amount": "10.00",
            "currency": "TWD",
            "idempotency_key": f"idem-{uuid.uuid4()}",
        },
    )
    assert r.status_code == 200
    return r.json()["payment_id"]


def test_webhook_success_changes_payment_to_success(client: TestClient) -> None:
    pid = _create_pending_payment(client)
    body = {
        "provider_transaction_id": "provider_tx_ok",
        "payment_id": pid,
        "event_type": "payment.succeeded",
    }
    wh = client.post("/webhooks/payment-provider", json=body)
    assert wh.status_code == 200
    data = wh.json()
    assert data["processed"] is True

    got = client.get(f"/payments/{pid}")
    assert got.json()["status"] == "SUCCESS"


def test_duplicate_webhook_does_not_process_twice(client: TestClient, db_session: Session) -> None:
    pid = _create_pending_payment(client)
    body = {
        "provider_transaction_id": "provider_tx_dup",
        "payment_id": pid,
        "event_type": "payment.succeeded",
    }
    first = client.post("/webhooks/payment-provider", json=body)
    assert first.status_code == 200
    assert first.json()["processed"] is True

    dup = client.post("/webhooks/payment-provider", json=body)
    assert dup.status_code == 200
    assert dup.json()["processed"] is False
    assert dup.json()["reason"] == "duplicate webhook event"

    n = db_session.scalar(select(func.count()).select_from(WebhookEvent))
    assert n == 1


def test_webhook_for_missing_payment_returns_404(client: TestClient) -> None:
    resp = client.post(
        "/webhooks/payment-provider",
        json={
            "provider_transaction_id": "missing",
            "payment_id": 999999,
            "event_type": "payment.succeeded",
        },
    )
    assert resp.status_code == 404


def test_webhook_failed_changes_payment_to_failed(client: TestClient) -> None:
    pid = _create_pending_payment(client)
    wh = client.post(
        "/webhooks/payment-provider",
        json={
            "provider_transaction_id": "provider_tx_fail",
            "payment_id": pid,
            "event_type": "payment.failed",
        },
    )
    assert wh.status_code == 200
    assert wh.json()["processed"] is True

    got = client.get(f"/payments/{pid}")
    assert got.json()["status"] == "FAILED"
