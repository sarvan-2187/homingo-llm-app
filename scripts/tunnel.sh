#!/usr/bin/env bash
# Backup path for the ID-photo link: a free, no-account Cloudflare quick tunnel.
# Gives a public https address for the backend so phones on mobile data can open the upload page.
# Usage: scripts/tunnel.sh   (needs `brew install cloudflared`; backend running on :8000)
set -euo pipefail
API=${BOLO_API_URL:-http://localhost:8000}
LOG=$(mktemp)
cloudflared tunnel --url "$API" >"$LOG" 2>&1 &
PID=$!
trap 'kill $PID 2>/dev/null' EXIT
for _ in $(seq 1 60); do
  URL=$(grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' "$LOG" | head -1 || true)
  [ -n "$URL" ] && break
  sleep 1
done
[ -n "${URL:-}" ] || { echo "tunnel did not start; see $LOG"; exit 1; }
AUTH=()
[ -n "${BOLO_SERVICE_TOKEN:-}" ] && AUTH=(-H "Authorization: Bearer $BOLO_SERVICE_TOKEN")
curl -s -X PUT "$API/api/public-url" "${AUTH[@]}" -H 'content-type: application/json' -d "{\"url\":\"$URL\"}"
echo; echo "Upload links now use $URL (Ctrl+C to stop the tunnel)"
wait $PID
