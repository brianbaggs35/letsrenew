#!/usr/bin/env bash
# Checks that Let's Renew serves the certificate it issues for itself. The app deploys that
# certificate to /data/tls/active as the app's own user, and the container loads it into nginx
# without a restart. Here a certificate is put there by hand (what a Let's Encrypt one would be),
# and then a wrong one, which must be refused.
# Reads LETSRENEW_HTTPS_PORT (default 8443).
set -euo pipefail

https_port="${LETSRENEW_HTTPS_PORT:-8443}"
work="$(mktemp -d)"
trap 'rm -r "$work"' EXIT

fingerprint() {
  openssl s_client -connect "127.0.0.1:$https_port" -servername localhost </dev/null 2>/dev/null |
    openssl x509 -noout -fingerprint -sha256
}

# Waits for the served certificate to be the wanted one.
wait_for_served() {
  local wanted="$1"
  for _ in $(seq 1 30); do
    if [[ "$(fingerprint)" == "$wanted" ]]; then return 0; fi
    sleep 1
  done
  return 1
}

make_certificate() {
  local name="$1" days="$2"
  openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -noenc -days "$days" \
    -subj "/CN=$name" -addext "subjectAltName=DNS:$name" \
    -keyout "$work/$name.key" -out "$work/$name.crt" 2>/dev/null
}

deploy() {
  local name="$1"
  docker compose cp "$work/$name.crt" letsrenew:/data/tls/active/fullchain.pem
  docker compose cp "$work/$name.key" letsrenew:/data/tls/active/privkey.pem
}

before="$(fingerprint)"

# A new certificate for the server's name is served.
make_certificate localhost 30
deploy localhost
wanted="$(openssl x509 -in "$work/localhost.crt" -noout -fingerprint -sha256)"
if [[ "$wanted" == "$before" ]] || ! wait_for_served "$wanted"; then
  echo "::error::The certificate in /data/tls/active wasn't served."
  exit 1
fi

# A certificate for another name is refused, and the one being served stays.
make_certificate another.example 30
deploy another.example
refused=false
for _ in $(seq 1 60); do
  logs="$(docker compose logs letsrenew 2>&1)"
  if grep -q "isn't for localhost" <<<"$logs"; then
    refused=true
    break
  fi
  sleep 1
done
if [[ "$refused" != "true" ]]; then
  echo "::error::The refused certificate wasn't reported in the log."
  exit 1
fi
if [[ "$(fingerprint)" != "$wanted" ]]; then
  echo "::error::A certificate for another name replaced the one being served."
  exit 1
fi

echo "Own certificate test passed."
