#!/usr/bin/env bash
# Checks a running Let's Renew container (started with docker compose) the way someone using it
# would, over HTTPS and checking the certificate it serves: the API refuses anonymous requests,
# answers the health check for the admin password, serves the web app, redirects plain HTTP to
# HTTPS, and keeps its database on a UNIX socket and nowhere else.
# Reads APP_PASSWORD, LETSRENEW_HTTPS_PORT (default 8443) and LETSRENEW_HTTP_PORT (default 8080).
set -euo pipefail

password="${APP_PASSWORD:?}"
https_port="${LETSRENEW_HTTPS_PORT:-8443}"
http_port="${LETSRENEW_HTTP_PORT:-8080}"
url="https://localhost:$https_port"
certificate="$(mktemp)"
trap 'rm -f "$certificate"' EXIT

# The certificate being served is the trust anchor: it is the one for this name.
docker compose exec -T letsrenew cat /run/letsrenew/tls/cert.pem >"$certificate"
curl_tls() { curl --silent --show-error --cacert "$certificate" "$@"; }

status="$(curl_tls -o /dev/null -w '%{http_code}' "$url/api/health")"
if [[ "$status" != "401" ]]; then
  echo "::error::An anonymous health check answered $status, not 401."
  exit 1
fi

health="$(curl_tls --fail -H "Authorization: Bearer $password" "$url/api/health")"
if ! jq --exit-status '.status == "ok" and (.version | type == "string")' <<<"$health" >/dev/null; then
  echo "::error::The health check answered $health."
  exit 1
fi

web_app="$(curl_tls --fail "$url/")"
if ! grep -q '<div id="app">' <<<"$web_app"; then
  echo "::error::The web app wasn't served at $url/."
  exit 1
fi

location="$(curl --silent --output /dev/null --write-out '%{redirect_url}' "http://localhost:$http_port/")"
if [[ "$location" != "https://localhost:$https_port/" ]]; then
  echo "::error::Plain HTTP redirected to '$location', not to HTTPS."
  exit 1
fi

# PostgreSQL 18, reached over its UNIX socket only: it listens on no network address.
psql_query() {
  local query="$1"
  docker compose exec -T letsrenew psql -X -h /run/postgresql -U letsrenew -d letsrenew -tAc "$query"
}
version="$(psql_query 'SHOW server_version_num')"
if [[ "${version:0:2}" != "18" ]]; then
  echo "::error::The database is version number $version, not PostgreSQL 18."
  exit 1
fi
listen="$(psql_query 'SHOW listen_addresses')"
if [[ -n "$listen" ]]; then
  echo "::error::PostgreSQL listens on '$listen'; it should only use its UNIX socket."
  exit 1
fi

echo "Smoke test passed."
