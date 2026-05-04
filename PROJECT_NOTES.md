# Project notes

Short reflections for recruiters and teammates: what we optimized for, what we gave up, and what would come next.

---

## What I learned

- **Idempotency is a contract**, not a single trick: clients need a stable business key (`merchant_id` + `idempotency_key`), and the server must define what “same request” means (here: same amounts/currency vs conflict).
- **Locks shorten races** but **constraints decide correctness**: Redis reduces overlapping work; the database unique keys decide who wins if two writers still collide.
- **Webhooks are at-least-once delivery** in practice: dedupe keys on the server (`provider_transaction_id` + `event_type`) plus a single commit for “state + audit row + ledger” keeps the story simple to reason about.
- **Ledger lines belong in the same transaction** as marking a payment succeeded when you want “either all effects or none.”
- **`SELECT … FOR UPDATE`** is a readable way to serialize updates to one payment row under MySQL when processing webhooks.

---

## Trade-offs

| Choice | Upside | Downside |
|--------|--------|-----------|
| Sync FastAPI + sync SQLAlchemy | Easy to read, demo-friendly | Fewer concurrent I/O wins than async stack |
| In-memory SQLite + fakeredis in tests | CI is fast, no Docker services | Production path (MySQL + real Redis) is not exercised in CI |
| Short Redis lock TTL (`EX 10`) | Automatic recovery if a worker dies holding the lock | Very slow handlers could outlive TTL; rare double work until DB uniqueness stops it |
| Two ledger lines only | Clear “minimal double-entry” story | Real accounting needs more accounts, reconciliation, immutability rules |
| No queue | Simpler deployment | Spikes and provider retries hit the API process directly |

---

## Why the Redis lock is not the only guarantee

- Locks can **expire**, **fail to be released** on crash, or be **bypassed** if a client talks to an old instance or a bug skips the lock path.
- Redis and the app are **not one atomic system** with MySQL; a commit in MySQL can succeed even if Redis is wrong or unavailable.
- So the **database unique constraint** on `(merchant_id, idempotency_key)` and **`IntegrityError` handling** remain the **durable** backstop that “at most one payment row exists for this key.”

---

## Why the DB unique constraint is still required

- **Correctness under concurrency**: two requests that pass a “check then insert” window can both try to insert; only the database can make that atomic.
- **Defense in depth**: if Redis is down, misconfigured, or the lock TTL races a slow request, uniqueness still prevents silent duplicates.
- **Clear failure mode**: a constraint violation maps to “this key already exists” instead of ambiguous double rows.
- Webhooks mirror the idea: **`(provider_transaction_id, event_type)`** uniqueness backs duplicate webhook responses even when two deliveries overlap.

---

## Future improvements

- **CI**: optional matrix (Python 3.11 / 3.12), `ruff` / `mypy`, coverage upload.
- **Runtime**: Dockerfile for the API; health checks wired to Compose; structured logging.
- **Domain**: signed webhooks, idempotency keys on the provider side, outbox pattern, stronger ledger invariants (see README).
