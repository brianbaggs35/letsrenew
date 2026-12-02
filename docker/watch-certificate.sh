#!/bin/sh
# Serves the certificate that Let's Renew issues for itself. The app deploys it, like any other
# certificate, to /data/tls/active (the "use this certificate for Let's Renew's own HTTPS" option);
# this script, which runs as root so the app never has to, notices a new or renewed one, checks
# it is fit to serve and makes nginx load it without a restart. One that is expired, for another
# name or doesn't match its key is refused, and the certificate being served stays.
set -eu

active=/data/tls/active
served=/run/letsrenew/tls/cert.pem
server_name="${LETSRENEW_SERVER_NAME:-localhost}"
interval="${LETSRENEW_CERTIFICATE_CHECK_SECONDS:-30}"
last=""

log() { echo "letsrenew: $*"; }

while true; do
    chain="$active/fullchain.pem"
    key="$active/privkey.pem"
    if [ -s "$chain" ] && [ -s "$key" ]; then
        current="$(sha256sum "$chain" "$key" | sha256sum | cut -d' ' -f1)"
        if [ "$current" != "$last" ]; then
            if message="$(/app/docker/check-certificate.sh "$chain" "$key" "$server_name" 2>&1)"; then
                /app/docker/install-certificate.sh "$chain" "$key"
                nginx -e stderr -s reload
                log "now serving the certificate in $active (expires $(openssl x509 -in "$served" -noout -enddate | cut -d= -f2))"
            else
                log "not serving the certificate in $active: $message"
            fi
            last="$current"
        fi
    fi
    sleep "$interval"
done
