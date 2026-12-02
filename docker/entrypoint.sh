#!/bin/sh
# Prepares the data volume, database, TLS certificate and nginx config, then hands the container
# to supervisord. Runs as root; every long-running process drops privileges.
set -eu

DATA_DIR=/data
PGDATA="$DATA_DIR/postgres"
TLS_DIR=/run/letsrenew/tls
: "${LETSRENEW_SERVER_NAME:=localhost}"
: "${LETSRENEW_HTTPS_PORT:=443}"
: "${LETSRENEW_UID:=10001}"
: "${LETSRENEW_GID:=10001}"
export LETSRENEW_SERVER_NAME

log() { echo "letsrenew: $*"; }

fail() {
    echo "letsrenew: $*" >&2
    exit 1
}

# Runs a command as a service account, without a login shell or PAM.
as_user() {
    user="$1"
    shift
    setpriv --reuid="$user" --regid="$user" --init-groups "$@"
}

[ -n "${APP_PASSWORD:-}" ] || fail "APP_PASSWORD must be set (the admin password)."
[ -n "${APP_ENCRYPTION_KEY:-}" ] || fail "APP_ENCRYPTION_KEY must be set (a Fernet key that encrypts saved DNS credentials)."
case "$LETSRENEW_UID:$LETSRENEW_GID" in
    *[!0-9:]* | 0:* | *:0) fail "LETSRENEW_UID and LETSRENEW_GID must be numbers other than 0." ;;
esac

umask 022
mkdir -p "$PGDATA" "$DATA_DIR/tls/active" "$DATA_DIR/certs" /run/postgresql /run/nginx \
    "$TLS_DIR" /var/cache/nginx /etc/nginx/letsrenew /etc/nginx/conf.d

# ---- The account the app runs as -----------------------------------------------------
# The app's files, and the certificate folders it is given, belong to whoever runs the container
# (LETSRENEW_UID/LETSRENEW_GID), so a host's Let's Encrypt directory can be shared with it.
deluser letsrenew >/dev/null 2>&1 || true
delgroup letsrenew >/dev/null 2>&1 || true
addgroup -S -g "$LETSRENEW_GID" letsrenew
adduser -S -D -H -u "$LETSRENEW_UID" -G letsrenew -h "$DATA_DIR" -s /sbin/nologin letsrenew
mkdir -p "$DATA_DIR/python" "$DATA_DIR/letsencrypt"
chown "$LETSRENEW_UID:$LETSRENEW_GID" "$DATA_DIR" "$DATA_DIR/tls" "$DATA_DIR/tls/active" \
    "$DATA_DIR/python" "$DATA_DIR/letsencrypt"
chown -R "$LETSRENEW_UID:$LETSRENEW_GID" "$DATA_DIR/tls/active" "$DATA_DIR/python" "$DATA_DIR/letsencrypt"
# A version 1.0.0 database is imported into Postgres once, by the app, which has to read it.
for legacy in "$DATA_DIR"/letsrenew.sqlite3*; do
    [ ! -e "$legacy" ] || chown "$LETSRENEW_UID:$LETSRENEW_GID" "$legacy"
done

# ---- Postgres ----------------------------------------------------------------------
# A volume created by an older image can hold the database under a different user ID.
pg_owner="$(stat -c %u "$PGDATA")"
[ -e "$PGDATA/PG_VERSION" ] && pg_owner="$(stat -c %u "$PGDATA/PG_VERSION")"
if [ "$pg_owner" != "$(id -u postgres)" ]; then
    log "handing the database files to the postgres user"
    chown -R postgres:postgres "$PGDATA"
fi
chown postgres:postgres "$PGDATA"
chmod 0700 "$PGDATA"
chown nginx:nginx /run/nginx /var/cache/nginx
# The database listens only on a unix socket, so nothing outside the container can connect. Only
# postgres and the app's group can enter the socket's folder, and the socket then trusts them: no
# password exists to leak.
chown "postgres:$LETSRENEW_GID" /run/postgresql
chmod 0750 /run/postgresql

if [ -s "$PGDATA/PG_VERSION" ]; then
    log "using the database already in the data volume (made $(date -r "$PGDATA/PG_VERSION" +%Y-%m-%d))"
else
    log "making a new database: the data volume has none (expected on the first start)"
    as_user postgres initdb -D "$PGDATA" --encoding=UTF8 --locale=C \
        --locale-provider=builtin --builtin-locale=C.UTF-8 \
        --auth-local=trust --auth-host=reject >/dev/null
    cat >>"$PGDATA/postgresql.conf" <<CONF

# Let's Renew
listen_addresses = ''
unix_socket_directories = '/run/postgresql'
unix_socket_permissions = 0777
log_destination = 'stderr'
log_min_messages = warning
CONF
fi
# Start it just long enough to make sure the role and database exist, which also repairs a volume
# that was stopped between initdb and creating them.
as_user postgres pg_ctl -D "$PGDATA" -w -o "-c listen_addresses=''" start >/dev/null
if ! as_user postgres psql -X -q -h /run/postgresql -d postgres -tAc \
    "SELECT 1 FROM pg_database WHERE datname = 'letsrenew'" | grep -q 1; then
    as_user postgres psql -X -v ON_ERROR_STOP=1 -q -h /run/postgresql -d postgres <<SQL
CREATE ROLE letsrenew LOGIN;
CREATE DATABASE letsrenew OWNER letsrenew;
REVOKE ALL ON DATABASE letsrenew FROM PUBLIC;
SQL
fi
as_user postgres pg_ctl -D "$PGDATA" -w -m fast stop >/dev/null

# ---- TLS -----------------------------------------------------------------------------
# Serve the certificate Let's Renew issued for itself (in /data/tls/active) when it is fit to
# serve; otherwise a self-signed one for LETSRENEW_SERVER_NAME, until one is issued from the web
# app ("Use this certificate for Let's Renew's own HTTPS"). watch-certificate.sh swaps in a new or
# renewed one without a restart.
chown root:nginx "$TLS_DIR"
chmod 0750 "$TLS_DIR"
active="$DATA_DIR/tls/active"
if [ -s "$active/fullchain.pem" ] && [ -s "$active/privkey.pem" ] &&
    message="$(/app/docker/check-certificate.sh "$active/fullchain.pem" "$active/privkey.pem" "$LETSRENEW_SERVER_NAME" 2>&1)"; then
    log "using the certificate in $active"
    /app/docker/install-certificate.sh "$active/fullchain.pem" "$active/privkey.pem"
else
    [ ! -s "$active/fullchain.pem" ] || log "not using the certificate in $active: $message"
    SELF_SIGNED="$DATA_DIR/certs/selfsigned"
    if [ ! -s "$SELF_SIGNED.crt" ] || [ "$(cat "$SELF_SIGNED.name" 2>/dev/null)" != "$LETSRENEW_SERVER_NAME" ]; then
        log "generating a self-signed certificate for $LETSRENEW_SERVER_NAME"
        (umask 077 && openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -noenc -days 825 \
            -subj "/CN=$LETSRENEW_SERVER_NAME" \
            -addext "subjectAltName=DNS:$LETSRENEW_SERVER_NAME,DNS:localhost,IP:127.0.0.1" \
            -keyout "$SELF_SIGNED.key" -out "$SELF_SIGNED.crt" 2>/dev/null)
        echo "$LETSRENEW_SERVER_NAME" >"$SELF_SIGNED.name"
    fi
    /app/docker/install-certificate.sh "$SELF_SIGNED.crt" "$SELF_SIGNED.key"
fi

# ---- nginx -----------------------------------------------------------------------------
if [ "$LETSRENEW_HTTPS_PORT" = 443 ]; then https_port_suffix=""; else https_port_suffix=":$LETSRENEW_HTTPS_PORT"; fi
# nginx also answers to localhost, which the container's own healthcheck connects to.
server_names="$LETSRENEW_SERVER_NAME"
[ "$LETSRENEW_SERVER_NAME" = localhost ] || server_names="$LETSRENEW_SERVER_NAME localhost"
cp /etc/nginx/letsrenew-templates/proxy.conf /etc/nginx/letsrenew-templates/security-headers.conf /etc/nginx/letsrenew/
sed -e "s|@SERVER_NAME@|$LETSRENEW_SERVER_NAME|g" \
    -e "s|@SERVER_NAMES@|$server_names|g" \
    -e "s|@HTTPS_PORT_SUFFIX@|$https_port_suffix|g" \
    /etc/nginx/letsrenew-templates/letsrenew.conf >/etc/nginx/conf.d/letsrenew.conf
nginx -e stderr -t -q

log "starting (https://$LETSRENEW_SERVER_NAME$https_port_suffix)"
exec supervisord -c /etc/supervisor/supervisord.conf
