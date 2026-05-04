# idempotent-payment-engine

## Highlights

- Idempotent payment processing with database-level and application-level guarantees
- Redis-based distributed locking to mitigate race conditions
- Webhook duplicate handling using database uniqueness constraints
- Transaction-safe updates with SELECT FOR UPDATE
- Simplified double-entry ledger modeling for payment accounting

---

Transaction-aware payment API demo: **idempotent creates**, **Redis row locks**, **MySQL transactions**, **deduplicated provider webhooks**, and **minimal double-entry ledger** on success.

---

## Project overview

This repository is a **small backend** that shows how to reduce duplicate charges and inconsistent state when:

- clients retry `POST /payments` with the same idempotency key;
- multiple instances hit the API at the same time;
- a payment provider sends the **same webhook more than once**.

It is intentionally **simple** (sync FastAPI + SQLAlchemy, no queue) so the patterns stay easy to read in interviews and code reviews.

**Config:** copy [`.env.example`](.env.example) to `.env` for local MySQL/Redis URLs and Compose credentials. **Design notes:** see [PROJECT_NOTES.md](PROJECT_NOTES.md).

---

## Problem this project solves

In real-world payment systems, retries from clients and duplicated callbacks from providers are common and must be handled safely.

Without safeguards, retries and concurrency can cause:

| Failure mode | What goes wrong |
|--------------|------------------|
| Duplicate creates | Same logical payment appears as multiple rows |
| Race on unique key | Two requests both insert; one crashes or returns confusing errors |
| Duplicate webhooks | Balance/status updated twice from one real-world event |
| Partial writes | Payment updated but webhook/ledger not recorded (or the opposite) |

This project addresses those with **DB uniqueness**, **Redis locks**, **single-commit transactions**, **webhook dedupe**, and **ledger guardrails**.

## Design trade-offs

- Redis lock is used to reduce contention, but not relied on for correctness
- Database constraints are the source of truth for idempotency
- System remains synchronous for simplicity and interview readability

---

## Architecture (text diagram)

```
┌─────────────┐
│ HTTP Client │
└──────┬──────┘
       │
       ▼
┌──────────────────────────────────────────────┐
│              FastAPI (uvicorn)               │
│  POST /payments   ──┐                        │
│  POST /webhooks   ──┼──► SQLAlchemy Session │
│  GET  /payments…  ──┘        │             │
└──────────────────────────────┼─────────────┘
       │                         │
       │ SET NX lock             │ COMMIT tx:
       ▼                         │ payments, webhook_events, ledger_entries
┌─────────────┐                  │
│   Redis     │                  ▼
│ lock:payment│           ┌─────────────┐
│ :merchant:… │           │   MySQL     │
└─────────────┘           │ (payments,  │
                          │  events,    │
                          │  ledger)    │
                          └─────────────┘
```

**Design intent**

- Redis lock reduces concurrent write conflicts at the application layer
- Database unique constraints guarantee final consistency
- SELECT FOR UPDATE ensures transactional safety during webhook processing
- Ledger entries are written only once to prevent financial duplication

**Flow summary**

1. **Create payment**: Redis lock → check `(merchant_id, idempotency_key)` → insert **PENDING** (unique constraint + `IntegrityError` fallback).
2. **Webhook**: Dedupe on `(provider_transaction_id, event_type)` → **`SELECT … FOR UPDATE`** on payment → update status → insert event → on **`payment.succeeded`**, insert **two ledger rows** once.
3. **Read**: `GET /payments/{id}` and `GET /payments/{id}/ledger`.

---

## Tech stack

| Layer | Choice |
|-------|--------|
| API | Python 3.x, **FastAPI**, Uvicorn |
| ORM / migrations | **SQLAlchemy 2**, **Alembic** |
| Database | **MySQL 8** (SQLite used only in tests) |
| Cache / locks | **Redis** (`SET key uuid NX EX 10`, Lua-safe unlock) |
| Tests | **pytest**, **httpx** TestClient, **fakeredis** |
| Containers | **Docker Compose** (MySQL + Redis; run the app locally) |

---

## API endpoints

| Method | Path | Purpose |
|--------|------|---------|
| `GET` | `/health` | Liveness / readiness (MySQL + Redis ping) |
| `POST` | `/payments` | Create idempotent payment (`merchant_id`, `amount`, `currency`, `idempotency_key`) |
| `GET` | `/payments/{payment_id}` | Fetch payment |
| `POST` | `/webhooks/payment-provider` | Provider callback (`provider_transaction_id`, `payment_id`, `event_type`) |
| `GET` | `/payments/{payment_id}/ledger` | List ledger lines for a payment |

---

## Idempotency design

- **Business key**: `(merchant_id, idempotency_key)` is **unique** in MySQL.
- **Behavior**: Same pair + same `amount`/`currency` → **return the existing payment** (HTTP 200).
- Same pair but **different amount/currency** → **409 Conflict** (misuse / bug signal).
- **Race fallback**: Concurrent inserts can hit **`IntegrityError`**; handler rolls back and **reloads** the winning row.

---

## Redis lock design (POST /payments only)

- **Key**: `lock:payment:{merchant_id}:{idempotency_key}`
- **Value**: random UUID token
- **Acquire**: `SET key token NX EX 10`
- **Release**: Lua script deletes **only if** stored value equals token (safe unlock).
- **Busy**: Cannot acquire lock → **423** with `"payment is being processed"`.
- **Important**: Locks **reduce** races; **unique constraint + IntegrityError** remain the source of truth.

---

## Webhook duplicate handling

- **Dedupe key**: `(provider_transaction_id, event_type)` unique in **`webhook_events`**.
- **Duplicate**: HTTP **200**, `{ "processed": false, "reason": "duplicate webhook event" }`.
- **Missing payment**: **404**.
- **`payment.succeeded`**: Set payment **SUCCESS**, insert webhook row (`processed: true`).
- **`payment.failed`**: Set payment **FAILED**, no ledger.
- **Concurrency**: Duplicate inserts → **`IntegrityError`** → rollback → treat as duplicate response.

Processing uses **`SELECT … FOR UPDATE`** on the payment row (strongest on MySQL).

---

## Ledger design

On **first successful** processing of **`payment.succeeded`** for that payment (no existing ledger rows):

| Account | Direction |
|---------|-----------|
| `merchant_pending` | **CREDIT** |
| `platform_cash` | **DEBIT** |

Same amount/currency as the payment row. **Duplicate webhooks** do not append ledger lines again.

---

## How to run with Docker Compose

Compose starts **MySQL** (host port **`13306`**) and **Redis** (`6379`). The FastAPI app is expected to run **on your machine** with Python.

1. Copy env template and edit if needed:

   ```bash
   cp .env.example .env
   ```

2. Start infra:

   ```bash
   docker compose up -d
   ```

3. Create a virtualenv, install deps, run migrations (see next section), then API:

   ```bash
   uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
   ```

Default `DATABASE_URL` in `.env.example` uses `127.0.0.1:13306` to match `docker-compose.yml`.

---

## How to run Alembic migrations

From the project root (with venv activated and `DATABASE_URL` set, e.g. via `.env`):

```bash
alembic upgrade head
```

To add a new revision after model changes (example):

```bash
alembic revision --autogenerate -m "describe change"
```

---

## How to run tests

```bash
pip install -r requirements.txt
pytest -q
```

Tests use **in-memory SQLite** and **fakeredis**; they do not require Docker.

---

## CI

On every **push** and **pull request**, GitHub Actions runs **`pytest -q`** on **Python 3.11** (see [`.github/workflows/ci.yml`](.github/workflows/ci.yml)). No MySQL or Redis service is started in CI.

---

## Demo scripts (curl)

With the API listening on `http://127.0.0.1:8000`:

```bash
chmod +x scripts/demo.sh scripts/concurrent_test.sh
./scripts/demo.sh
./scripts/concurrent_test.sh
```

Override base URL:

```bash
BASE_URL=http://localhost:8080 ./scripts/demo.sh
```

### Manual curl (quick reference)

**Create payment**

```bash
curl -s -X POST http://127.0.0.1:8000/payments \
  -H "Content-Type: application/json" \
  -d '{"merchant_id":"m_demo","amount":"100.00","currency":"TWD","idempotency_key":"idem-001"}'
```

**Idempotent replay** (same body → same `payment_id`)

```bash
curl -s -X POST http://127.0.0.1:8000/payments \
  -H "Content-Type: application/json" \
  -d '{"merchant_id":"m_demo","amount":"100.00","currency":"TWD","idempotency_key":"idem-001"}'
```

**Webhook succeeded** (replace `PAYMENT_ID`)

```bash
curl -s -X POST http://127.0.0.1:8000/webhooks/payment-provider \
  -H "Content-Type: application/json" \
  -d '{"provider_transaction_id":"provider_tx_001","payment_id":PAYMENT_ID,"event_type":"payment.succeeded"}'
```

**Duplicate webhook** (same JSON again → `processed: false`)

```bash
curl -s -X POST http://127.0.0.1:8000/webhooks/payment-provider \
  -H "Content-Type: application/json" \
  -d '{"provider_transaction_id":"provider_tx_001","payment_id":PAYMENT_ID,"event_type":"payment.succeeded"}'
```

**Ledger**

```bash
curl -s http://127.0.0.1:8000/payments/PAYMENT_ID/ledger
```

---

## Future improvements

Longer rationale and trade-offs: [PROJECT_NOTES.md](PROJECT_NOTES.md).

- **Outbox / queue** for webhooks and async settlement
- **Stronger ledger invariants** (triggers, balance checks, immutable journal)
- **Provider signature verification** (HMAC) and replay window
- **Observability**: structured logs, metrics, tracing IDs
- **Async SQLAlchemy** + connection pool tuning for high load
- **Multi-currency** rounding policy and FX source
- **Dockerfile** for the API service alongside Compose

---

## License

See [LICENSE](LICENSE) if present in the repository.
