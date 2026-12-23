#!/usr/bin/env bash
# Checks the running container end to end: TLS and HTTP redirect, login and authenticated API
# reads/writes, frontend assets, and PostgreSQL over its UNIX socket only.
# Reads APP_PASSWORD, LETSRENEW_HTTPS_PORT (default 8443) and LETSRENEW_HTTP_PORT (default 8080).
# SMOKE_KEEP_TEST_PROVIDER leaves a test provider for the post-restart persistence check;
# SMOKE_EXPECT_PERSISTED checks for and removes that provider after the restart.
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
api_get() {
  local path="$1"
  curl_tls --fail --header "Authorization: Bearer $token" "$url$path"
}
api_request() {
  local method="$1" path="$2" payload="$3"
  curl_tls --fail --request "$method" \
    --header "Authorization: Bearer $token" \
    --header "Content-Type: application/json" \
    --data "$payload" "$url$path"
}

status="$(curl_tls -o /dev/null -w '%{http_code}' "$url/api/health")"
if [[ "$status" != "401" ]]; then
  echo "::error::An anonymous health check answered $status, not 401."
  exit 1
fi

status="$(curl_tls -o /dev/null -w '%{http_code}' "$url/api/certificates")"
if [[ "$status" != "401" ]]; then
  echo "::error::An unauthenticated certificate request answered $status, not 401."
  exit 1
fi

login_payload="$(jq -n --arg password "${password}wrong" '{username: "admin", password: $password}')"
status="$(curl_tls --header "Content-Type: application/json" --data "$login_payload" \
  -o /dev/null -w '%{http_code}' "$url/api/login")"
if [[ "$status" != "401" ]]; then
  echo "::error::An incorrect login answered $status, not 401."
  exit 1
fi

login_payload="$(jq -n --arg password "$password" '{username: "admin", password: $password}')"
login="$(curl_tls --fail --header "Content-Type: application/json" --data "$login_payload" \
  "$url/api/login")"
token="$(jq --exit-status --raw-output '.token | strings | select(length > 0)' <<<"$login")"

health="$(api_get /api/health)"
if ! jq --exit-status '.status == "ok" and (.version | type == "string")' <<<"$health" >/dev/null; then
  echo "::error::The health check answered $health."
  exit 1
fi

certificates="$(api_get /api/certificates)"
if ! jq --exit-status 'type == "array"' <<<"$certificates" >/dev/null; then
  echo "::error::The certificates endpoint didn't return a JSON array."
  exit 1
fi

catalog="$(api_get /api/providers/catalog)"
if ! jq --exit-status \
  'type == "array" and any(.[]; .plugin == "cloudflare" and .package == "certbot-dns-cloudflare")' \
  <<<"$catalog" >/dev/null; then
  echo "::error::The DNS provider catalog didn't return the expected Cloudflare entry."
  exit 1
fi

provider_name="CI smoke provider"
if [[ "${SMOKE_EXPECT_PERSISTED:-false}" == "true" ]]; then
  providers="$(api_get /api/providers)"
  provider_matches="$(jq -c --arg name "$provider_name" \
    '[.[] | select(.name == $name)]' <<<"$providers")"
  if [[ "$(jq 'length' <<<"$provider_matches")" != "1" ]]; then
    echo "::error::The test provider wasn't preserved across the container restart."
    exit 1
  fi
  provider_id="$(jq --exit-status --raw-output '.[0].id | select(type == "number")' \
    <<<"$provider_matches")"
else
  provider_payload="$(jq -n --arg name "$provider_name" \
    --arg credential "smoke-test-not-a-real-credential" \
    '{name: $name, plugin: "ci-smoke", package: "certbot-dns-ci-smoke",
      credentials: {api_token: $credential}, options: {}}')"
  provider_response="$(api_request POST /api/providers "$provider_payload")"
  provider_id="$(jq --exit-status --raw-output '.id | select(type == "number")' \
    <<<"$provider_response")"
fi

providers="$(api_get /api/providers)"
if ! jq --exit-status --argjson id "$provider_id" --arg name "$provider_name" \
  'any(.[]; .id == $id and .name == $name and .plugin == "ci-smoke"
    and .package == "certbot-dns-ci-smoke" and .enabled == true and .has_credentials == true)' \
  <<<"$providers" >/dev/null; then
  echo "::error::The test provider wasn't returned with its expected metadata."
  exit 1
fi
if grep -Fq "smoke-test-not-a-real-credential" <<<"$providers"; then
  echo "::error::The provider API exposed its credential."
  exit 1
fi

if [[ "${SMOKE_KEEP_TEST_PROVIDER:-false}" != "true" ]]; then
  update="$(api_request PUT "/api/providers/$provider_id/enabled" '{"enabled":false}')"
  if ! jq --exit-status '.status == "updated"' <<<"$update" >/dev/null; then
    echo "::error::The test provider couldn't be disabled."
    exit 1
  fi
  providers="$(api_get /api/providers)"
  if ! jq --exit-status --argjson id "$provider_id" \
    'any(.[]; .id == $id and .enabled == false)' <<<"$providers" >/dev/null; then
    echo "::error::The provider enabled state wasn't persisted."
    exit 1
  fi

  deleted="$(api_request DELETE "/api/providers/$provider_id" '')"
  if ! jq --exit-status '.status == "deleted"' <<<"$deleted" >/dev/null; then
    echo "::error::The test provider couldn't be deleted."
    exit 1
  fi
  providers="$(api_get /api/providers)"
  if ! jq --exit-status 'type == "array"' <<<"$providers" >/dev/null; then
    echo "::error::The providers endpoint didn't return a JSON array after deletion."
    exit 1
  fi
  if jq --exit-status --argjson id "$provider_id" \
    'any(.[]; .id == $id)' <<<"$providers" >/dev/null; then
    echo "::error::The deleted test provider is still present."
    exit 1
  fi
fi

# DNS plugins are installed with pip while the app runs, so the app's Python has to have it.
if ! docker compose exec -T letsrenew /opt/venv/bin/python -m pip --version >/dev/null; then
  echo "::error::The app's Python has no pip, so DNS plugins couldn't be installed."
  exit 1
fi

web_app="$(curl_tls --fail "$url/")"
if ! grep -q '<div id="app">' <<<"$web_app"; then
  echo "::error::The web app wasn't served at $url/."
  exit 1
fi
if ! grep -qE 'src="/assets/[^"]+\.js"' <<<"$web_app"; then
  echo "::error::The web app didn't reference a JavaScript bundle."
  exit 1
fi

mapfile -t assets < <(
  grep -oE '(src|href)="/assets/[^"]+"' <<<"$web_app" | cut -d '"' -f2 | sort -u
)
if ((${#assets[@]} == 0)); then
  echo "::error::The web app didn't reference any built assets."
  exit 1
fi
for asset in "${assets[@]}"; do
  asset_size="$(curl_tls --fail --output /dev/null --write-out '%{size_download}' "$url$asset")"
  if [[ ! "$asset_size" =~ ^[1-9][0-9]*$ ]]; then
    echo "::error::The frontend asset $asset was empty."
    exit 1
  fi
done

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
