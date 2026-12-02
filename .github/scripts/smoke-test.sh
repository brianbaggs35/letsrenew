#!/usr/bin/env bash
# Checks a running Let's Renew container the way someone using it would: the API refuses
# anonymous requests, answers the health check for the admin password, and serves the web app.
# Reads LETSRENEW_URL (default http://127.0.0.1:8000) and APP_PASSWORD.
set -euo pipefail

url="${LETSRENEW_URL:-http://127.0.0.1:8000}"
password="${APP_PASSWORD:?}"

status="$(curl -sS -o /dev/null -w '%{http_code}' "$url/api/health")"
if [[ "$status" != "401" ]]; then
  echo "::error::An anonymous health check answered $status, not 401."
  exit 1
fi

curl --fail --silent --show-error -H "Authorization: Bearer $password" "$url/api/health" >/dev/null

if ! curl --fail --silent --show-error "$url/" | grep -q '<div id="app">'; then
  echo "::error::The web app wasn't served at $url/."
  exit 1
fi

echo "Smoke test passed."
