#!/bin/sh
# Waits for Postgres, then serves the API on loopback for nginx. The API creates and upgrades its
# tables itself when it starts (and imports a version 1.0.0 SQLite database once).
set -eu
cd /app

until pg_isready -q -h /run/postgresql -U letsrenew -d letsrenew; do sleep 1; done

exec uvicorn app:app --host 127.0.0.1 --port 8000 --no-access-log \
    --proxy-headers --forwarded-allow-ips 127.0.0.1 --no-server-header
