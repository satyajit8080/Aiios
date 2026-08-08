#!/usr/bin/env bash
# Usage: BASE=http://localhost:8000 IMG=./sample.jpg ./scripts/test_endpoints.sh
set -euo pipefail
BASE="${BASE:-http://localhost:8000}"
IMG="${IMG:-./sample.jpg}"

echo "== healthz =="
curl -s "$BASE/healthz"; echo

echo "== upload =="
curl -s -F "file=@${IMG};type=image/jpeg" "$BASE/v1/uploads"; echo

echo "== enhance (scale=4, face_enhance=true) =="
JOB=$(curl -s -F "file=@${IMG};type=image/jpeg" -F "scale=4" -F "face_enhance=true" -F "mode=standard" "$BASE/v1/enhance")
echo "$JOB"
JOB_ID=$(echo "$JOB" | python3 -c "import sys,json;print(json.load(sys.stdin)['jobId'])")

echo "== poll status until terminal =="
for i in $(seq 1 60); do
  RES=$(curl -s "$BASE/v1/enhance/$JOB_ID")
  echo "$RES"
  ST=$(echo "$RES" | python3 -c "import sys,json;print(json.load(sys.stdin)['status'])")
  [ "$ST" = "succeeded" ] && break
  [ "$ST" = "failed" ] && { echo "FAILED"; exit 1; }
  sleep 2
done

echo "== download result =="
curl -s "$BASE/v1/enhance/$JOB_ID/image" -o enhanced.png
echo "saved enhanced.png"

echo "== webhook format (dev: no signature required) =="
curl -s -X POST "$BASE/hooks/replicate" -H 'Content-Type: application/json' \
  -d '{"id":"REPLICATE_PREDICTION_ID","status":"succeeded","output":"https://example.com/out.png"}'; echo
