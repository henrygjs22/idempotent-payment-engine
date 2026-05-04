#!/usr/bin/env bash
# Fire several concurrent POST /payments with the SAME merchant_id + idempotency_key.
# Expected: typically ONE creator wins (HTTP 200); others may get HTTP 423 while the lock is held.
# After workers finish, one sequential replay returns HTTP 200 with the same payment_id.
#
# Usage: ./scripts/concurrent_test.sh
#        BASE_URL=http://127.0.0.1:8000 CONCURRENT_REQUESTS=15 ./scripts/concurrent_test.sh

set -u

BASE_URL="${BASE_URL:-http://127.0.0.1:8000}"
CONCURRENT_REQUESTS="${CONCURRENT_REQUESTS:-12}"

WORKDIR="$(mktemp -d "${TMPDIR:-/tmp}/idemp_concurrent_XXXXXX" 2>/dev/null || true)"
if [[ -z "${WORKDIR}" || ! -d "${WORKDIR}" ]]; then
  WORKDIR="${TMPDIR:-/tmp}/idemp_concurrent_$$"
  mkdir -p "${WORKDIR}"
fi
trap 'rm -rf "${WORKDIR}"' EXIT

TS="$(date +%s 2>/dev/null || echo 0)"
RUN_KEY="concurrent-idem-${TS}-$$"
BODY="$(printf '{"merchant_id":"concurrent_demo","amount":"10.00","currency":"TWD","idempotency_key":"%s"}' "${RUN_KEY}")"

echo "BASE_URL=${BASE_URL}"
echo "CONCURRENT_REQUESTS=${CONCURRENT_REQUESTS}"
echo "idempotency_key=${RUN_KEY}"
echo "temp_dir=${WORKDIR}"
echo
echo "== Burst: concurrent POST /payments (watch for HTTP 200 vs 423)"
echo

pids=()
for i in $(seq 1 "${CONCURRENT_REQUESTS}"); do
  (
    out="${WORKDIR}/w_${i}.json"
    code="$(curl -sS -o "${out}" -w "%{http_code}" \
      -X POST "${BASE_URL}/payments" \
      -H "Content-Type: application/json" \
      -d "${BODY}" 2>/dev/null || echo "000")"
    echo "worker ${i}: HTTP ${code}"
    if [[ -s "${out}" ]]; then
      head -c 220 "${out}"
      echo
    fi
  ) &
  pids+=($!)
done

for pid in "${pids[@]}"; do
  wait "${pid}"
done

echo
echo "== Cooldown: single sequential replay (HTTP 200, stable idempotent read)"
SEQ_OUT="${WORKDIR}/seq.json"
SEQ_CODE="$(curl -sS -o "${SEQ_OUT}" -w "%{http_code}" \
  -X POST "${BASE_URL}/payments" \
  -H "Content-Type: application/json" \
  -d "${BODY}")"
echo "sequential: HTTP ${SEQ_CODE}"
cat "${SEQ_OUT}"
echo
echo
echo "If the burst showed HTTP 423, Redis lock rejected overlapping work on the same key."
echo "Temp files removed via trap when this script exits."
