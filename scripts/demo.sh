#!/usr/bin/env bash
# Demo: idempotent payment create, webhook success, duplicate webhook, ledger read.
# Prereq: API running (e.g. uvicorn app.main:app --reload) and DB migrated.
# Usage: ./scripts/demo.sh   or   BASE_URL=http://host:port ./scripts/demo.sh

set -euo pipefail

BASE_URL="${BASE_URL:-http://127.0.0.1:8000}"

if command -v python3 >/dev/null 2>&1; then
  PY=python3
elif command -v python >/dev/null 2>&1; then
  PY=python
else
  echo "Need python or python3 to parse JSON payment_id." >&2
  exit 1
fi

json_field() {
  # usage: json_field JSON_STRING key
  "$PY" -c "import json,sys; print(json.loads(sys.argv[1])[sys.argv[2]])" "$1" "$2"
}

echo "== 1) Create payment"
CREATE_BODY='{"merchant_id":"demo_merchant","amount":"100.50","currency":"TWD","idempotency_key":"demo-idempotency-001"}'
CREATE_RESP="$(curl -sS -X POST "${BASE_URL}/payments" \
  -H "Content-Type: application/json" \
  -d "${CREATE_BODY}")"
echo "$CREATE_RESP"
PAYMENT_ID="$(json_field "$CREATE_RESP" payment_id)"
echo "PAYMENT_ID=${PAYMENT_ID}"

echo
echo "== 2) Retry same payment (idempotent — same payment_id)"
RETRY_RESP="$(curl -sS -X POST "${BASE_URL}/payments" \
  -H "Content-Type: application/json" \
  -d "${CREATE_BODY}")"
echo "$RETRY_RESP"
RETRY_ID="$(json_field "$RETRY_RESP" payment_id)"
if [[ "${PAYMENT_ID}" != "${RETRY_ID}" ]]; then
  echo "Expected same payment_id on retry." >&2
  exit 1
fi

echo
echo "== 3) Webhook payment.succeeded (first time)"
WH1='{"provider_transaction_id":"demo_provider_tx_001","payment_id":'"${PAYMENT_ID}"',"event_type":"payment.succeeded"}'
WH1_RESP="$(curl -sS -X POST "${BASE_URL}/webhooks/payment-provider" \
  -H "Content-Type: application/json" \
  -d "${WH1}")"
echo "$WH1_RESP"

echo
echo "== 4) Duplicate webhook (same provider_transaction_id + event_type)"
WH2_RESP="$(curl -sS -X POST "${BASE_URL}/webhooks/payment-provider" \
  -H "Content-Type: application/json" \
  -d "${WH1}")"
echo "$WH2_RESP"

echo
echo "== 5) Fetch ledger entries"
curl -sS "${BASE_URL}/payments/${PAYMENT_ID}/ledger"
echo
echo
echo "Demo finished."
