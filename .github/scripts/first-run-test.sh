#!/usr/bin/env bash
# Checks first-run setup on a container that was started without APP_PASSWORD: the API refuses
# everything but setup, the one-time code is printed in the container log and opens the account
# step, setup finishes with a username and password, and its routes are gone afterwards.
# Reads LETSRENEW_HTTPS_PORT (default 8443). It does not call Let's Encrypt.
set -euo pipefail

https_port="${LETSRENEW_HTTPS_PORT:-8443}"
url="https://localhost:$https_port"
password="first-run-password-12"
certificate="$(mktemp)"
trap 'rm -f "$certificate"' EXIT

docker compose exec -T letsrenew cat /run/letsrenew/tls/cert.pem >"$certificate"
curl_tls() { curl --silent --show-error --cacert "$certificate" "$@"; }
post_json() {
  local path="$1" payload="$2"
  shift 2
  curl_tls --request POST --header "Content-Type: application/json" "$@" \
    --data "$payload" "$url$path"
}
status_of() {
  curl_tls -o /dev/null -w '%{http_code}' "$@"
}
expect_status() {
  local expected="$1" what="$2" actual="$3"
  if [[ "$actual" != "$expected" ]]; then
    echo "::error::$what answered $actual, not $expected."
    exit 1
  fi
}

state="$(curl_tls --fail "$url/api/setup/status" | jq -r .state)"
if [[ "$state" != "needs_account" ]]; then
  echo "::error::A new install reported the setup state '$state', not needs_account."
  exit 1
fi
expect_status 401 "The certificate list before setup" "$(status_of "$url/api/certificates")"

# The code is printed in the container's log, which is where an owner reads it.
code=""
for _ in $(seq 1 30); do
  code="$(docker compose logs --no-color letsrenew | sed -n 's/.*Setup code: \([A-Z0-9-]*\).*/\1/p' | tail -n 1)"
  [[ -n "$code" ]] && break
  sleep 1
done
if [[ -z "$code" ]]; then
  echo "::error::The setup code was not printed in the container log."
  exit 1
fi

wrong="$(jq -n '{code: "AAAA-AAAA-AAAA"}')"
expect_status 401 "A wrong setup code" \
  "$(status_of --request POST --header "Content-Type: application/json" --data "$wrong" "$url/api/setup/verify")"

account="$(jq -n --arg password "$password" '{username: "firstrun", password: $password}')"
expect_status 401 "Creating the account without the setup pass" \
  "$(status_of --request POST --header "Content-Type: application/json" --data "$account" "$url/api/setup/account")"

pass="$(post_json /api/setup/verify "$(jq -n --arg code "$code" '{code: $code}')" --fail | jq -r .setup_token)"
token="$(post_json /api/setup/account "$account" --fail --header "X-Setup-Token: $pass" | jq -r .token)"
if [[ -z "$token" || "$token" == "null" ]]; then
  echo "::error::Setup did not return a session token."
  exit 1
fi

state="$(curl_tls --fail "$url/api/setup/status" | jq -r .state)"
if [[ "$state" != "in_progress" ]]; then
  echo "::error::After the account was made the setup state was '$state', not in_progress."
  exit 1
fi
expect_status 200 "The certificate list with the new session" \
  "$(status_of --header "Authorization: Bearer $token" "$url/api/certificates")"
expect_status 404 "Creating a second account" \
  "$(status_of --request POST --header "Content-Type: application/json" --header "X-Setup-Token: $pass" --data "$account" "$url/api/setup/account")"

curl_tls --fail --request POST --header "Authorization: Bearer $token" "$url/api/setup/complete" >/dev/null
state="$(curl_tls --fail "$url/api/setup/status" | jq -r .state)"
if [[ "$state" != "complete" ]]; then
  echo "::error::After setup finished the state was '$state', not complete."
  exit 1
fi
expect_status 404 "Setup routes after setup" \
  "$(status_of --request POST --header "Authorization: Bearer $token" "$url/api/setup/complete")"

login="$(post_json /api/login "$account" --fail)"
if [[ "$(jq -r '.token | length > 0' <<<"$login")" != "true" ]]; then
  echo "::error::The new account could not sign in."
  exit 1
fi
echo "First-run setup works."
