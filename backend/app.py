import asyncio
import base64
import hashlib
import hmac
import importlib.metadata
import io
import json
import os
import platform
import posixpath
import re
import secrets
import shlex
import shutil
import site
import socket
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import uuid
import weakref
from collections import deque
from collections.abc import Callable, Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path, PurePath
from typing import IO, Annotated, Any, Literal, cast
from urllib.parse import urlsplit

import paramiko
import psycopg
from anyio import to_thread
from cryptography import x509
from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi import Path as PathParameter
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from paramiko.hostkeys import HostKeyEntry
from paramiko.sftp import SFTPError
from psycopg import sql
from psycopg.rows import DictRow, dict_row
from pydantic import BaseModel, Field, model_validator
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers.exceptions import InvalidAuthenticationResponse, InvalidRegistrationResponse
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
LEGACY_SQLITE_PATH = DATA_DIR / "letsrenew.sqlite3"
# PostgreSQL is reached over a UNIX socket by default (the single image's database listens on
# nothing else); LETSRENEW_DATABASE_URL points tests and development at another server.
DATABASE_URL = os.environ.get(
    "LETSRENEW_DATABASE_URL", "host=/run/postgresql dbname=letsrenew user=letsrenew"
)
APP_TLS_DIR = Path(os.environ.get("LETSRENEW_TLS_DIR", "/data/tls/active"))
LE_DIR = DATA_DIR / "letsencrypt"
APP_VERSION = "1.1.7"
PROVIDER_NOT_FOUND = "DNS provider not found"
CERTIFICATE_NOT_FOUND = "Certificate not found"
MANAGED_CERTIFICATE_NOT_FOUND = "Managed certificate not found"
RENEWAL_AUTOMATION_NOT_FOUND = "Renewal automation not found"
HOOK_NOT_FOUND = "Deployment hook not found"
PRIVATE_KEY_FILENAME = "privkey.pem"
CERTIFICATE_FILENAME = "fullchain.pem"
# Certbot's `live/` directory also holds these two; hooks can deliver them as well.
EXTRA_CERTIFICATE_FILENAMES = ("cert.pem", "chain.pem")
HOOK_OUTPUT_LIMIT = 500
CERTBOT_TIMEOUT_SECONDS = 1800
# What the progress window keeps of one running request, and how many requests it remembers.
PROGRESS_LINE_LIMIT = 100
PROGRESS_LINE_LENGTH = 500
PROGRESS_JOB_LIMIT = 20
# The most a log keeps of what a command printed, and how much of its end the list shows.
LOG_DETAIL_LIMIT = 20_000
LOG_PREVIEW_LIMIT = 300
LOG_RETENTION_DAYS = 90
LOG_PAGE_SIZE = 100
MAX_LOG_PAGE_SIZE = 500
MAX_ROW_ID = 2**63 - 1
REMOTE_NOT_FOUND = "Remote connection not found"
PASSKEY_AUTHENTICATION_FAILED = "Passkey authentication failed"
# Each address of a machine gets this long to answer, and all of them together this long. A name
# can have several addresses (IPv4 and IPv6, or one per network); the first may go nowhere.
SSH_CONNECT_TIMEOUT = 8
SSH_CONNECT_TOTAL_TIMEOUT = 30
# A DNS server that is busy or restarting answers "try again", so a name is looked up again.
DNS_RETRY_SECONDS = (1, 3)
# How long the background check waits before it tries again a machine it could not reach, such as
# right after a restart, before the network is up. Only the last failure is logged.
REMOTE_CHECK_RETRY_SECONDS = (60, 300, 900)
# The greeting and the key exchange that follow, and then the login. Logins are the slow part on
# firewalls and routers, which often look up the name of every client before they answer.
SSH_BANNER_TIMEOUT = 30
SSH_HANDSHAKE_TIMEOUT = 30
SSH_AUTH_TIMEOUT = 60
# SFTP either starts at once or not at all; a machine that stays quiet has no working SFTP.
SFTP_START_TIMEOUT = 10
# A login that took longer than this gets a hint about slow logins.
SLOW_LOGIN_SECONDS = 5
# The most a command-based directory listing or file read takes in.
SHELL_OUTPUT_LIMIT = 4_000_000
# One SFTP request or command read; a machine that stops answering fails instead of hanging.
SSH_OPERATION_TIMEOUT = 30
# Keeps a quiet connection alive through firewalls and notices a machine that has gone away.
SSH_KEEPALIVE_SECONDS = 15
# An open connection nobody has used for this long is closed.
SSH_IDLE_SECONDS = 90
CERTIFICATES_DIR = Path(os.environ.get("CERTIFICATES_DIR", "/certificates"))
DEPLOY_DIR = Path(os.environ.get("DEPLOY_DIR", "/deploy"))
# The host folder with the SSH keys that remote connections may use, mounted read-only.
SSH_KEYS_DIR = Path(os.environ.get("SSH_KEYS_DIR", "/ssh-keys"))
MAX_KEY_FILES = 200
MAX_KEY_FOLDER_DEPTH = 3
CREDENTIALS_DIR = Path(tempfile.gettempdir()) / "letsrenew-credentials"
PASSWORD = os.environ.get("APP_PASSWORD", "")
KEY = os.environ.get("APP_ENCRYPTION_KEY", "")
RENEW_BEFORE_DAYS = int(os.environ.get("RENEW_BEFORE_DAYS", "14"))
ADMIN_ACCOUNT_ID = 1


API_TOKEN = "API token"
API_KEY = "API key"
IONOS_DEFAULT_ENDPOINT = "https://api.hosting.ionos.com"


def _field(key: str, label: str, secret: bool = True, optional: bool = False) -> dict[str, Any]:
    return {"key": key, "label": label, "secret": secret, "optional": optional}


# The DNS providers that Let's Renew can set up with a form. `fields` are what the settings page
# asks for. A field is `secret` (hidden as it is typed, and never sent back) unless it is a setting
# such as an endpoint, region, server or algorithm rather than a key, token or account secret.
# Most Certbot plugins read an INI credentials file; Amazon Route 53 reads the standard AWS
# environment variables instead ("env"), and Google Cloud DNS reads a service account JSON file
# ("json"). Anything else can still be added with a custom plugin and raw credentials.
PROVIDER_CATALOG: list[dict[str, Any]] = [
    {
        "name": "IONOS",
        "plugin": "ionos",
        "package": "certbot-dns-ionos",
        "fields": [
            _field("dns_ionos_prefix", "API key prefix"),
            _field("dns_ionos_secret", "API key secret"),
            _field("dns_ionos_endpoint", "API endpoint", secret=False, optional=True),
        ],
    },
    {
        "name": "Amazon Route 53",
        "plugin": "route53",
        "package": "certbot-dns-route53",
        "mode": "env",
        "env": {
            "aws_access_key_id": "AWS_ACCESS_KEY_ID",
            "aws_secret_access_key": "AWS_SECRET_ACCESS_KEY",
            "aws_default_region": "AWS_DEFAULT_REGION",
        },
        "fields": [
            _field("aws_access_key_id", "Access key ID"),
            _field("aws_secret_access_key", "Secret access key"),
            _field("aws_default_region", "Region", secret=False, optional=True),
        ],
    },
    {
        "name": "Cloudflare",
        "plugin": "cloudflare",
        "package": "certbot-dns-cloudflare",
        "fields": [_field("dns_cloudflare_api_token", API_TOKEN)],
    },
    {
        "name": "DigitalOcean",
        "plugin": "digitalocean",
        "package": "certbot-dns-digitalocean",
        "fields": [_field("dns_digitalocean_token", API_TOKEN)],
    },
    {
        "name": "Google Cloud DNS",
        "plugin": "google",
        "package": "certbot-dns-google",
        "mode": "json",
        "fields": [_field("service_account_json", "Service account JSON")],
    },
    {
        "name": "DNSimple",
        "plugin": "dnsimple",
        "package": "certbot-dns-dnsimple",
        "fields": [_field("dns_dnsimple_token", API_TOKEN)],
    },
    {
        "name": "DNS Made Easy",
        "plugin": "dnsmadeeasy",
        "package": "certbot-dns-dnsmadeeasy",
        "fields": [
            _field("dns_dnsmadeeasy_api_key", API_KEY),
            _field("dns_dnsmadeeasy_secret_key", "Secret key"),
        ],
    },
    {
        "name": "Gehirn",
        "plugin": "gehirn",
        "package": "certbot-dns-gehirn",
        "fields": [
            _field("dns_gehirn_api_token", API_TOKEN),
            _field("dns_gehirn_api_secret", "API secret"),
        ],
    },
    {
        "name": "Linode",
        "plugin": "linode",
        "package": "certbot-dns-linode",
        "fields": [_field("dns_linode_key", API_KEY)],
    },
    {
        "name": "LuaDNS",
        "plugin": "luadns",
        "package": "certbot-dns-luadns",
        "fields": [
            _field("dns_luadns_email", "Account email", secret=False),
            _field("dns_luadns_token", API_TOKEN),
        ],
    },
    {
        "name": "NS1",
        "plugin": "nsone",
        "package": "certbot-dns-nsone",
        "fields": [_field("dns_nsone_api_key", API_KEY)],
    },
    {
        "name": "OVH",
        "plugin": "ovh",
        "package": "certbot-dns-ovh",
        "fields": [
            _field("dns_ovh_endpoint", "Endpoint", secret=False),
            _field("dns_ovh_application_key", "Application key"),
            _field("dns_ovh_application_secret", "Application secret"),
            _field("dns_ovh_consumer_key", "Consumer key"),
        ],
    },
    {
        "name": "RFC 2136",
        "plugin": "rfc2136",
        "package": "certbot-dns-rfc2136",
        "fields": [
            _field("dns_rfc2136_server", "Server", secret=False),
            _field("dns_rfc2136_port", "Port", secret=False, optional=True),
            _field("dns_rfc2136_name", "Key name", secret=False),
            _field("dns_rfc2136_secret", "Key secret"),
            _field("dns_rfc2136_algorithm", "Algorithm", secret=False),
        ],
    },
    {
        "name": "Sakura Cloud",
        "plugin": "sakuracloud",
        "package": "certbot-dns-sakuracloud",
        "fields": [
            _field("dns_sakuracloud_api_token", API_TOKEN),
            _field("dns_sakuracloud_api_secret", "API secret"),
        ],
    },
]
PLUGIN_INSTALL_LOCK = threading.Lock()
CERTBOT_LOCK = threading.Lock()


@contextmanager
def db() -> Iterator[psycopg.Connection[DictRow]]:
    # The connection context commits when the block ends and rolls back when it raises.
    connection = psycopg.Connection[DictRow].connect(DATABASE_URL, row_factory=dict_row)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode(),
        salt=salt,
        n=2**15,
        r=8,
        p=1,
        maxmem=64 * 1024 * 1024,
    )
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algorithm, salt_hex, digest_hex = stored_hash.split("$", 2)
        if algorithm != "scrypt":
            return False
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.scrypt(
            password.encode(),
            salt=bytes.fromhex(salt_hex),
            n=2**15,
            r=8,
            p=1,
            maxmem=64 * 1024 * 1024,
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


SETUP_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0, O, 1 or I to misread
SETUP_CODE_GROUPS = 3
SETUP_CODE_GROUP_SIZE = 4
SETUP_MAX_WRONG_CODES = 5
SETUP_TOKEN_SECONDS = 3600


class SetupGate:
    """The one-time code that opens the first-run wizard, and the pass it hands out.

    The code is printed to the container's log, so only someone who can read the log can start
    the wizard. It lives in memory only: it never reaches the database, a restart makes a new one,
    and it works once. Entering it right returns a pass for the account step; entering it wrong
    too often replaces it, so it can't be guessed.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._code: str | None = None
        self._wrong = 0
        self._pass_hash: str | None = None
        self._pass_expires = 0.0

    @staticmethod
    def _normalize(code: str) -> str:
        return "".join(character for character in code.upper() if character.isalnum())

    def _open(self) -> str:
        groups = (
            "".join(secrets.choice(SETUP_CODE_ALPHABET) for _ in range(SETUP_CODE_GROUP_SIZE))
            for _ in range(SETUP_CODE_GROUPS)
        )
        code = "-".join(groups)
        self._code = code
        self._wrong = 0
        self._pass_hash = None
        print(
            "\n"
            "============================================================\n"
            "  Let's Renew first-run setup\n"
            f"  Setup code: {code}\n"
            "  Open the app in your browser and enter this code to create the\n"
            "  administrator account. The code works once. A new one is printed\n"
            "  here whenever the container starts.\n"
            "============================================================\n",
            flush=True,
        )
        return code

    def ensure_code(self) -> None:
        """Makes sure a code is waiting, or a pass that was handed out is still good."""
        with self._lock:
            if self._code is None and not self._pass_is_good():
                self._open()

    def _pass_is_good(self) -> bool:
        return self._pass_hash is not None and time.monotonic() < self._pass_expires

    def verify_code(self, code: str) -> tuple[str | None, bool]:
        """Checks a code. Returns a pass for the account step (None when the code is wrong) and
        whether this guess used up the allowed wrong codes and so replaced the code."""
        with self._lock:
            if self._code is None:
                self._open()
            expected = self._normalize(self._code or "")
            if not hmac.compare_digest(self._normalize(code).encode(), expected.encode()):
                self._wrong += 1
                replaced = self._wrong >= SETUP_MAX_WRONG_CODES
                if replaced:
                    self._open()
                return None, replaced
            token = secrets.token_urlsafe(32)
            self._code = None
            self._wrong = 0
            self._pass_hash = hashlib.sha256(token.encode()).hexdigest()
            self._pass_expires = time.monotonic() + SETUP_TOKEN_SECONDS
            return token, False

    def accepts(self, token: str) -> bool:
        if not token or len(token) > 128:
            return False
        digest = hashlib.sha256(token.encode()).hexdigest()
        with self._lock:
            return self._pass_is_good() and hmac.compare_digest(digest, self._pass_hash or "")

    def close(self) -> None:
        """Forgets the code and the pass, once the account exists."""
        with self._lock:
            self._code = None
            self._pass_hash = None
            self._wrong = 0


setup_gate = SetupGate()


def issue_session(connection: psycopg.Connection[DictRow]) -> str:
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    connection.execute("DELETE FROM admin_sessions WHERE expires_at <= CURRENT_TIMESTAMP")
    connection.execute(
        """INSERT INTO admin_sessions (token_hash, expires_at)
        VALUES (%s, CURRENT_TIMESTAMP + INTERVAL '12 hours')""",
        (token_hash,),
    )
    return token


def session_is_valid(token: str) -> bool:
    if not token or len(token) > 128:
        return False
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    with db() as connection:
        row = connection.execute(
            "SELECT 1 FROM admin_sessions WHERE token_hash = %s AND expires_at > CURRENT_TIMESTAMP",
            (token_hash,),
        ).fetchone()
    return row is not None


def encode_base64url(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def decode_base64url(value: str) -> bytes:
    try:
        return base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)
    except (TypeError, ValueError) as exc:
        raise HTTPException(400, "Invalid passkey response") from exc


def passkey_challenge(credential: dict[str, Any], purpose: str) -> bytes:
    try:
        client_data_encoded = credential["response"]["clientDataJSON"]
        client_data = json.loads(decode_base64url(client_data_encoded))
        challenge = decode_base64url(client_data["challenge"])
    except (KeyError, TypeError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise HTTPException(400, "Invalid passkey response") from exc

    with db() as connection:
        consumed = connection.execute(
            """DELETE FROM passkey_challenges
            WHERE challenge = %s AND purpose = %s AND expires_at > CURRENT_TIMESTAMP
            RETURNING challenge""",
            (challenge, purpose),
        ).fetchone()
    if consumed is None:
        raise HTTPException(400, "Passkey challenge is invalid or expired")
    return challenge


def passkey_context(request: Request) -> tuple[str, str]:
    relying_party_id = request.url.hostname
    origin = request.headers.get("origin", "")
    forwarded_scheme = request.headers.get("x-forwarded-proto", request.url.scheme)
    try:
        parsed_origin = urlsplit(origin)
        origin_hostname = parsed_origin.hostname
        origin_port = parsed_origin.port
    except ValueError as exc:
        raise HTTPException(400, "Passkeys require the app's HTTPS origin") from exc
    if (
        not relying_party_id
        or not origin_hostname
        or forwarded_scheme != "https"
        or parsed_origin.scheme != "https"
        or origin_hostname.lower() != relying_party_id.lower()
        or parsed_origin.username
        or parsed_origin.password
        or parsed_origin.path
        or parsed_origin.query
        or parsed_origin.fragment
        or origin_port == 0
    ):
        raise HTTPException(400, "Passkeys require the app's HTTPS origin")
    if origin_port is None:
        return relying_party_id, f"https://{origin_hostname.lower()}"
    return relying_party_id, f"https://{parsed_origin.netloc.lower()}"


def key_type(connection: psycopg.Connection[DictRow], table: str, column: str) -> str | None:
    """The SQL type of a column, or None when the table or column doesn't exist yet."""
    row = connection.execute(
        "SELECT data_type FROM information_schema.columns "
        "WHERE table_schema = current_schema() AND table_name = %s AND column_name = %s",
        (table, column),
    ).fetchone()
    return row["data_type"] if row else None


def migrate_certificate_ids(connection: psycopg.Connection[DictRow]) -> None:
    """Gives certificates random UUIDs in place of the numbers that were easy to guess.

    Each certificate keeps its automations and hooks. Runs once, in the caller's transaction, so a
    failure leaves the old numbers untouched.
    """
    if key_type(connection, "certificates", "id") != "bigint":
        return
    connection.execute(
        "ALTER TABLE certificates ADD COLUMN new_id UUID NOT NULL DEFAULT gen_random_uuid()"
    )
    if key_type(connection, "renewal_automations", "certificate_id"):
        connection.execute("ALTER TABLE renewal_automations ADD COLUMN new_certificate_id UUID")
        connection.execute(
            "UPDATE renewal_automations SET new_certificate_id = certificates.new_id "
            "FROM certificates WHERE certificates.id = renewal_automations.certificate_id"
        )
        connection.execute("ALTER TABLE renewal_automations DROP COLUMN certificate_id")
        connection.execute(
            "ALTER TABLE renewal_automations RENAME COLUMN new_certificate_id TO certificate_id"
        )
    if key_type(connection, "deploy_hooks", "certificate_id"):
        connection.execute("ALTER TABLE deploy_hooks ADD COLUMN new_certificate_id UUID")
        connection.execute(
            "UPDATE deploy_hooks SET new_certificate_id = certificates.new_id "
            "FROM certificates WHERE certificates.id = deploy_hooks.certificate_id"
        )
        connection.execute("ALTER TABLE deploy_hooks DROP COLUMN certificate_id")
        connection.execute(
            "ALTER TABLE deploy_hooks RENAME COLUMN new_certificate_id TO certificate_id"
        )
    connection.execute("ALTER TABLE certificates DROP COLUMN id")
    connection.execute("ALTER TABLE certificates RENAME COLUMN new_id TO id")
    connection.execute("ALTER TABLE certificates ADD PRIMARY KEY (id)")
    if key_type(connection, "renewal_automations", "certificate_id"):
        connection.execute(
            "ALTER TABLE renewal_automations ALTER COLUMN certificate_id SET NOT NULL, "
            "ADD UNIQUE (certificate_id), "
            "ADD FOREIGN KEY (certificate_id) REFERENCES certificates(id) ON DELETE CASCADE"
        )
    if key_type(connection, "deploy_hooks", "certificate_id"):
        connection.execute(
            "ALTER TABLE deploy_hooks ALTER COLUMN certificate_id SET NOT NULL, "
            "ADD FOREIGN KEY (certificate_id) REFERENCES certificates(id) ON DELETE CASCADE"
        )


def migrate_reusable_hooks(connection: psycopg.Connection[DictRow]) -> None:
    """Turns the hooks that each belonged to one certificate into shared hooks.

    A hook used to carry its certificate and how it last ran. Both now live in `hook_assignments`
    (one row for each certificate that uses the hook), so the same hook can serve several.
    """
    if key_type(connection, "deploy_hooks", "certificate_id") is None:
        return
    connection.execute(
        """INSERT INTO hook_assignments
        (hook_id, certificate_id, last_run_at, last_status, last_detail)
        SELECT id, certificate_id, last_run_at, last_status, last_detail FROM deploy_hooks
        ON CONFLICT DO NOTHING"""
    )
    connection.execute(
        "ALTER TABLE deploy_hooks DROP COLUMN certificate_id, DROP COLUMN last_run_at, "
        "DROP COLUMN last_status, DROP COLUMN last_detail"
    )


def migrate_automation_ids(connection: psycopg.Connection[DictRow]) -> None:
    if key_type(connection, "renewal_automations", "id") != "bigint":
        return
    connection.execute("ALTER TABLE renewal_automations ALTER COLUMN id DROP IDENTITY")
    connection.execute(
        "ALTER TABLE renewal_automations ALTER COLUMN id TYPE UUID USING gen_random_uuid()"
    )
    connection.execute(
        "ALTER TABLE renewal_automations ALTER COLUMN id SET DEFAULT gen_random_uuid()"
    )


def initialize() -> Fernet:
    try:
        cipher = Fernet(KEY.encode())
    except (ValueError, TypeError) as exc:
        raise RuntimeError("APP_ENCRYPTION_KEY must be a valid Fernet key") from exc
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if CREDENTIALS_DIR.exists():
        for stale_credential_file in CREDENTIALS_DIR.glob("provider-*.ini"):
            stale_credential_file.unlink()
    with db() as connection:
        connection.execute(
            """CREATE TABLE IF NOT EXISTS providers (
                id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
                name TEXT NOT NULL,
                plugin TEXT NOT NULL,
                package TEXT NOT NULL,
                config TEXT NOT NULL
            )"""
        )
        connection.execute(
            """CREATE TABLE IF NOT EXISTS certificates (
                id UUID DEFAULT gen_random_uuid() PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                domains TEXT NOT NULL,
                cert_path TEXT NOT NULL,
                key_path TEXT,
                deploy_path TEXT,
                managed BOOLEAN NOT NULL DEFAULT FALSE,
                provider_id BIGINT,
                created_at TEXT NOT NULL
            )"""
        )
        migrate_certificate_ids(connection)
        connection.execute(
            """CREATE TABLE IF NOT EXISTS renewal_automations (
                id UUID DEFAULT gen_random_uuid() PRIMARY KEY,
                certificate_id UUID NOT NULL UNIQUE
                    REFERENCES certificates(id) ON DELETE CASCADE,
                enabled BOOLEAN NOT NULL DEFAULT TRUE,
                created_at TEXT NOT NULL
            )"""
        )
        connection.execute(
            """CREATE TABLE IF NOT EXISTS deploy_hooks (
                id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
                name TEXT NOT NULL,
                kind TEXT NOT NULL CHECK (kind IN ('copy', 'symlink', 'command')),
                remote_connection_id BIGINT,
                directory TEXT,
                link_target_directory TEXT,
                command TEXT,
                all_files BOOLEAN NOT NULL DEFAULT FALSE,
                enabled BOOLEAN NOT NULL DEFAULT TRUE,
                created_at TEXT NOT NULL
            )"""
        )
        # A hook is shared: each certificate that uses it has a row here, which also keeps how
        # the hook last went for that certificate.
        connection.execute(
            """CREATE TABLE IF NOT EXISTS hook_assignments (
                hook_id BIGINT NOT NULL REFERENCES deploy_hooks(id) ON DELETE CASCADE,
                certificate_id UUID NOT NULL REFERENCES certificates(id) ON DELETE CASCADE,
                last_run_at TEXT,
                last_status TEXT,
                last_detail TEXT,
                PRIMARY KEY (hook_id, certificate_id)
            )"""
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS hook_assignments_certificate ON hook_assignments "
            "(certificate_id)"
        )
        migrate_reusable_hooks(connection)
        connection.execute(
            """CREATE TABLE IF NOT EXISTS certificate_logs (
                id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
                certificate_name TEXT NOT NULL,
                level TEXT NOT NULL CHECK (level IN ('info', 'warning', 'error')),
                message TEXT NOT NULL,
                detail TEXT,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )"""
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS certificate_logs_name_id "
            "ON certificate_logs (certificate_name, id DESC)"
        )
        migrate_automation_ids(connection)
        connection.execute(
            """CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )"""
        )
        connection.execute(
            """CREATE TABLE IF NOT EXISTS remote_connections (
                id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                host TEXT NOT NULL,
                port INTEGER NOT NULL,
                username TEXT NOT NULL,
                auth_method TEXT NOT NULL,
                key_path TEXT,
                secrets TEXT NOT NULL,
                created_at TEXT NOT NULL
            )"""
        )
        connection.execute(
            """CREATE TABLE IF NOT EXISTS admin_account (
                id SMALLINT PRIMARY KEY CHECK (id = 1),
                password_hash TEXT NOT NULL,
                user_handle BYTEA NOT NULL
            )"""
        )
        connection.execute(
            """CREATE TABLE IF NOT EXISTS admin_sessions (
                token_hash TEXT PRIMARY KEY,
                expires_at TIMESTAMPTZ NOT NULL
            )"""
        )
        connection.execute(
            """CREATE TABLE IF NOT EXISTS passkeys (
                credential_id BYTEA PRIMARY KEY,
                public_key BYTEA NOT NULL,
                sign_count BIGINT NOT NULL DEFAULT 0,
                name TEXT NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        connection.execute(
            """CREATE TABLE IF NOT EXISTS passkey_challenges (
                challenge BYTEA PRIMARY KEY,
                purpose TEXT NOT NULL CHECK (purpose IN ('registration', 'authentication')),
                expires_at TIMESTAMPTZ NOT NULL
            )"""
        )
        # An account made before the setup wizard has a name, and its setup is already done.
        connection.execute(
            "ALTER TABLE admin_account "
            "ADD COLUMN IF NOT EXISTS username TEXT NOT NULL DEFAULT 'admin', "
            "ADD COLUMN IF NOT EXISTS setup_completed BOOLEAN NOT NULL DEFAULT TRUE"
        )
        # APP_PASSWORD is the older way to create the account, kept for installs that are set
        # up by a script. Without it, the first person to open the app runs the setup wizard.
        if PASSWORD:
            connection.execute(
                """INSERT INTO admin_account (id, password_hash, user_handle)
                VALUES (%s, %s, %s) ON CONFLICT (id) DO NOTHING""",
                (ADMIN_ACCOUNT_ID, hash_password(PASSWORD), secrets.token_bytes(32)),
            )
        # Columns added after the first release, so upgraded databases get them too.
        connection.execute(
            "ALTER TABLE certificates "
            "ADD COLUMN IF NOT EXISTS location TEXT NOT NULL DEFAULT 'local', "
            "ADD COLUMN IF NOT EXISTS remote_connection_id BIGINT, "
            "ADD COLUMN IF NOT EXISTS remote_deploy_path TEXT, "
            "ADD COLUMN IF NOT EXISTS remote_info TEXT"
        )
        # A certificate set up for renewal without a new one being issued keeps its old files
        # until its first renewal; until then these say where they are and who to register as.
        connection.execute(
            "ALTER TABLE certificates "
            "ADD COLUMN IF NOT EXISTS pending_issue BOOLEAN NOT NULL DEFAULT FALSE, "
            "ADD COLUMN IF NOT EXISTS account_email TEXT, "
            "ADD COLUMN IF NOT EXISTS source_connection_id BIGINT"
        )
        connection.execute("ALTER TABLE remote_connections ADD COLUMN IF NOT EXISTS host_key TEXT")
        # Enabled providers are offered when a certificate is issued; existing ones stay enabled.
        connection.execute(
            "ALTER TABLE providers ADD COLUMN IF NOT EXISTS enabled BOOLEAN NOT NULL DEFAULT TRUE"
        )
        import_legacy_sqlite(connection)
        connection.execute(
            """INSERT INTO renewal_automations (certificate_id, enabled, created_at)
            SELECT id, TRUE, created_at FROM certificates WHERE managed
            ON CONFLICT (certificate_id) DO NOTHING"""
        )
    return cipher


def import_legacy_sqlite(connection: psycopg.Connection[DictRow]) -> None:
    """Copies the rows of a v1.0.0 SQLite database into an empty PostgreSQL one, once.

    The provider credentials stay encrypted with the same key, so they are copied as they are.
    The SQLite file is renamed afterwards and kept as a backup.
    """
    if not LEGACY_SQLITE_PATH.is_file():
        return
    has_rows = connection.execute(
        "SELECT EXISTS (SELECT 1 FROM providers) OR EXISTS (SELECT 1 FROM certificates) AS found"
    ).fetchone()
    if has_rows and has_rows["found"]:
        return
    legacy = sqlite3.connect(LEGACY_SQLITE_PATH)
    legacy.row_factory = sqlite3.Row
    try:
        providers = legacy.execute("SELECT * FROM providers").fetchall()
        certificates = legacy.execute("SELECT * FROM certificates").fetchall()
    finally:
        legacy.close()
    for provider in providers:
        connection.execute(
            "INSERT INTO providers (id, name, plugin, package, config) VALUES (%s, %s, %s, %s, %s)",
            tuple(provider[column] for column in ("id", "name", "plugin", "package", "config")),
        )
    for certificate in certificates:
        connection.execute(
            """INSERT INTO certificates
            (name, domains, cert_path, key_path, deploy_path, managed, provider_id, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            (
                certificate["name"],
                certificate["domains"],
                certificate["cert_path"],
                certificate["key_path"],
                certificate["deploy_path"],
                bool(certificate["managed"]),
                certificate["provider_id"],
                certificate["created_at"],
            ),
        )
    connection.execute(
        "SELECT setval(pg_get_serial_sequence('providers', 'id'), "
        "COALESCE((SELECT MAX(id) FROM providers), 0) + 1, false)"
    )
    LEGACY_SQLITE_PATH.rename(LEGACY_SQLITE_PATH.with_suffix(".sqlite3.migrated"))


cipher = initialize()


class CredentialsUnreadable(Exception):
    """Saved provider credentials can't be decrypted with this install's key."""


def decrypt_config(value: str) -> dict[str, Any]:
    try:
        return json.loads(cipher.decrypt(value.encode()).decode())
    except (InvalidToken, ValueError) as exc:
        raise CredentialsUnreadable from exc


DEFAULT_SETTINGS: dict[str, Any] = {
    "acme_email": "",
    "acme_staging": False,
    "renew_before_days": RENEW_BEFORE_DAYS,
    # Where browsing a remote machine starts, and where its certificates are usually found.
    "remote_certificate_directory": "/etc/letsencrypt/live",
    # Remote commands run after a renewal (to reload a web server) are off until switched on.
    "allow_remote_commands": False,
    "hook_timeout_seconds": 30,
}


def load_settings() -> dict[str, Any]:
    with db() as connection:
        rows = connection.execute("SELECT key, value FROM settings").fetchall()
    stored = {row["key"]: json.loads(row["value"]) for row in rows}
    return {key: stored.get(key, default) for key, default in DEFAULT_SETTINGS.items()}


ProgressStage = Literal["plugin", "certbot", "copy", "hooks"]


@dataclass
class JobProgress:
    """What a request that issues or renews is doing, for the progress window that asks."""

    certificate: str = ""
    stage: ProgressStage = "plugin"
    # How many certificates are finished, for a request that renews several.
    completed: int = 0
    lines: deque[str] = field(default_factory=lambda: deque(maxlen=PROGRESS_LINE_LIMIT))


progress_jobs: dict[str, JobProgress] = {}
PROGRESS_LOCK = threading.Lock()
# Set for the request that asked to be followed; threads started to do its work inherit it.
current_progress: ContextVar[JobProgress | None] = ContextVar("current_progress", default=None)


def start_progress(job_id: str) -> JobProgress:
    job = JobProgress()
    with PROGRESS_LOCK:
        progress_jobs[job_id] = job
        # The oldest are forgotten, so the list can't grow without end.
        for old in list(progress_jobs)[:-PROGRESS_JOB_LIMIT]:
            del progress_jobs[old]
    return job


async def track_progress(x_progress_id: str | None = Header(default=None, max_length=64)):
    """Follows this request when the web app sent an id to ask about it with.

    It is an async generator so that the value it sets is seen by the request and the threads
    it starts, and is put back when the request is over.
    """
    job = None
    if x_progress_id and re.fullmatch(PROGRESS_ID_PATTERN, x_progress_id):
        job = start_progress(x_progress_id)
    token = current_progress.set(job)
    try:
        yield
    finally:
        current_progress.reset(token)


PROGRESS_ID_PATTERN = r"[0-9a-f]{32}"
TRACKS_PROGRESS = [Depends(track_progress)]


def report_line(line: str, job: JobProgress | None = None) -> None:
    job = job or current_progress.get()
    text = line.strip()
    if job is not None and text:
        with PROGRESS_LOCK:
            job.lines.append(text[:PROGRESS_LINE_LENGTH])


def report_completed(completed: int) -> None:
    job = current_progress.get()
    if job is not None:
        with PROGRESS_LOCK:
            job.completed = completed


def report_stage(stage: ProgressStage, certificate: str) -> None:
    job = current_progress.get()
    if job is not None:
        with PROGRESS_LOCK:
            job.certificate, job.stage = certificate, stage


def log_event(certificate: str, level: str, message: str, detail: str | None = None) -> None:
    """Writes one line to the Logs page. A log must never break the work it describes."""
    report_line(message)
    # PostgreSQL text can't hold NUL bytes, and command output may contain them.
    clean_detail = (detail or "").replace("\x00", "")[:LOG_DETAIL_LIMIT]
    try:
        with db() as connection:
            connection.execute(
                "INSERT INTO certificate_logs (certificate_name, level, message, detail) "
                "VALUES (%s, %s, %s, %s)",
                (certificate, level, message.replace("\x00", ""), clean_detail or None),
            )
    except Exception as exc:
        print(f"Could not log '{message}' for {certificate}: {exc}", flush=True)


def certbot_output(result: subprocess.CompletedProcess[str]) -> str:
    """Everything Certbot printed, for the log. The end is kept, where it says what went wrong."""
    parts = [(part or "").strip() for part in (result.stdout, result.stderr)]
    return "\n".join(part for part in parts if part)[-LOG_DETAIL_LIMIT:]


def failure_text(exc: Exception) -> str:
    """What a log says about a failure: HTTP errors are written for people, the rest isn't."""
    if isinstance(exc, HTTPException):
        return str(exc.detail)
    return "Unexpected error. See the server log for details."


def prune_logs() -> None:
    with db() as connection:
        connection.execute(
            "DELETE FROM certificate_logs WHERE created_at < now() - make_interval(days => %s)",
            (LOG_RETENTION_DAYS,),
        )


def catalog_entry(plugin: str) -> dict[str, Any]:
    return next((item for item in PROVIDER_CATALOG if item["plugin"] == plugin), {})


def certificate_summary(cert: x509.Certificate) -> dict[str, str]:
    names = cert.issuer.get_attributes_for_oid(
        x509.oid.NameOID.ORGANIZATION_NAME
    ) or cert.issuer.get_attributes_for_oid(x509.oid.NameOID.COMMON_NAME)
    return {
        "issued_at": cert.not_valid_before_utc.isoformat(),
        "expires_at": cert.not_valid_after_utc.isoformat(),
        "issuer": str(names[0].value) if names else "",
    }


def certificate_details(row: DictRow) -> dict[str, Any]:
    result = dict(row)
    remote_info = result.pop("remote_info", None)
    result.pop("automation_created_at", None)
    result.pop("certificate_id", None)
    result.pop("account_email", None)
    source_connection_id = result.setdefault("source_connection_id", None)
    result["pending_issue"] = bool(result.get("pending_issue"))
    result["location"] = result.get("location") or "local"
    result.setdefault("remote_connection_id", None)
    result.setdefault("remote_deploy_path", None)
    result.setdefault("remote_connection_name", None)
    result["automation_id"] = result.get("automation_id")
    result["automation_enabled"] = bool(result.get("automation_enabled"))
    try:
        # An imported remote certificate lives on the other machine, so what was read from it
        # when it was imported or last checked is shown.
        if source_is_remote(result, source_connection_id):
            info = json.loads(remote_info or "{}")
            summary = {key: info[key] for key in ("issued_at", "expires_at", "issuer")}
            available = True
        else:
            cert_path = Path(result["cert_path"])
            summary = certificate_summary(x509.load_pem_x509_certificate(cert_path.read_bytes()))
            available = cert_path.is_file()
        days_left = (
            datetime.fromisoformat(summary["expires_at"]) - datetime.now(UTC)
        ).total_seconds() / 86400
        result.update(
            summary,
            days_left=max(0, int(days_left)),
            expired=days_left <= 0,
            available=available,
        )
    except (OSError, ValueError, KeyError):
        result.update(
            issued_at=None,
            expires_at=None,
            issuer=None,
            days_left=None,
            expired=None,
            available=False,
        )
    result["managed"] = bool(result["managed"])
    result["serves_app"] = result["deploy_path"] == str(APP_TLS_DIR)
    result["domains"] = json.loads(result["domains"])
    return result


def source_is_remote(certificate: Mapping[str, Any], source_connection_id: int | None) -> bool:
    """Whether the certificate file in use is one that lives on another machine."""
    if certificate.get("pending_issue"):
        # Set up for renewal but not issued yet: the file is still the one that was added.
        return source_connection_id is not None
    return certificate["location"] == "remote" and not certificate["managed"]


def renewal_automation_details(row: DictRow) -> dict[str, Any]:
    return {
        "id": row["automation_id"],
        "certificate_id": row["certificate_id"],
        "enabled": bool(row["automation_enabled"]),
        "created_at": row["automation_created_at"],
        "certificate": certificate_details(row),
    }


def ensure_plugin(package: str) -> None:
    with PLUGIN_INSTALL_LOCK:
        try:
            importlib.metadata.distribution(package)
            return
        except importlib.metadata.PackageNotFoundError:
            pass
        report_line(f"Installing the DNS plugin {package}")
        result = subprocess.run(
            [sys.executable, "-m", "pip", "install", "--user", "--no-input", package],
            capture_output=True,
            text=True,
            timeout=600,
        )
        if result.returncode:
            raise HTTPException(502, f"Could not install DNS plugin: {result.stderr[-2000:]}")
        load_installed_packages()


def load_installed_packages() -> None:
    """Lets this process see what was just installed.

    The folder for later installs does not exist until the first one, so it isn't on the path of
    an API that started before it, and the plugin would look as if it were still missing.
    """
    user_site = site.getusersitepackages()
    if os.path.isdir(user_site) and user_site not in sys.path:
        site.addsitedir(user_site)
    importlib.invalidate_caches()


def normalized_package(name: str) -> str:
    """The one spelling of a package name, as PyPI treats "A_b.c" and "a-b-c" as the same."""
    return re.sub(r"[-_.]+", "-", name).lower()


def installed_plugins() -> dict[str, str]:
    """The installed DNS plugins, by package name: Certbot's own and those providers use."""
    with db() as connection:
        saved = connection.execute("SELECT package FROM providers").fetchall()
    wanted = {normalized_package(item["package"]) for item in [*PROVIDER_CATALOG, *saved]}
    plugins = {}
    for distribution in importlib.metadata.distributions():
        name = normalized_package(distribution.metadata["Name"])
        if name in wanted or name.startswith("certbot-"):
            plugins[name] = distribution.version
    return plugins


def write_credentials(
    provider_id: int, credentials: dict[str, str], raw: str | None = None
) -> Path:
    if raw is None and any(
        not re.fullmatch(r"[a-zA-Z0-9_-]+", key) or "\n" in value or "\r" in value
        for key, value in credentials.items()
    ):
        raise HTTPException(422, "Invalid DNS credential field")
    CREDENTIALS_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    CREDENTIALS_DIR.chmod(0o700)
    credential_file = CREDENTIALS_DIR / f"provider-{provider_id}.ini"
    descriptor = os.open(credential_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w") as credential_stream:
        credential_stream.write(
            raw
            if raw is not None
            else "".join(f"{key} = {value}\n" for key, value in credentials.items())
        )
    return credential_file


def prepare_credentials(
    provider_id: int, plugin: str, credentials: dict[str, str]
) -> tuple[Path | None, dict[str, str]]:
    """Puts a provider's credentials where its Certbot plugin reads them.

    Returns the credentials file to pass to Certbot (None when the plugin takes none) and the
    environment variables to add to Certbot's environment.
    """
    entry = catalog_entry(plugin)
    mode = entry.get("mode", "ini")
    if mode == "env":
        names = entry["env"]
        return None, {names[key]: value for key, value in credentials.items() if key in names}
    if mode == "json":
        return write_credentials(provider_id, {}, credentials.get("service_account_json", "")), {}
    if plugin == "ionos" and not credentials.get("dns_ionos_endpoint"):
        credentials = {**credentials, "dns_ionos_endpoint": IONOS_DEFAULT_ENDPOINT}
    return write_credentials(provider_id, credentials), {}


def collect_lines(stream: IO[str], lines: list[str], job: JobProgress | None) -> None:
    for line in stream:
        lines.append(line)
        report_line(line, job)


def run_certbot(
    command: list[str], environment: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    """Runs Certbot like `subprocess.run`, also showing each line it prints as it comes."""
    job = current_progress.get()
    output: list[str] = []
    errors: list[str] = []
    with subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        errors="replace",
        # Without this Python holds its lines back until Certbot ends.
        env={**os.environ, **environment, "PYTHONUNBUFFERED": "1"},
    ) as process:
        readers = [
            threading.Thread(target=collect_lines, args=(stream, lines, job), daemon=True)
            for stream, lines in ((process.stdout, output), (process.stderr, errors))
        ]
        for reader in readers:
            reader.start()
        try:
            process.wait(timeout=CERTBOT_TIMEOUT_SECONDS)
        except BaseException:
            process.kill()
            raise
        finally:
            for reader in readers:
                reader.join()
    return subprocess.CompletedProcess(
        command, process.returncode, "".join(output), "".join(errors)
    )


@contextmanager
def certbot_turn() -> Iterator[None]:
    """One Certbot run at a time: says so when this one has to wait for another."""
    if not CERTBOT_LOCK.acquire(blocking=False):
        report_line("Waiting for another certificate to finish first")
        CERTBOT_LOCK.acquire()
    try:
        yield
    finally:
        CERTBOT_LOCK.release()


def issue_certificate(
    name: str,
    domains: list[str],
    email: str,
    provider_id: int,
    deploy_path: str | None,
    remote_connection_id: int | None = None,
    remote_deploy_path: str | None = None,
) -> list[dict[str, Any]]:
    with db() as connection:
        provider = connection.execute(
            "SELECT * FROM providers WHERE id = %s", (provider_id,)
        ).fetchone()
    if provider is None:
        raise HTTPException(404, PROVIDER_NOT_FOUND)
    config = decrypt_config(provider["config"])
    plugin = provider["plugin"]
    report_stage("plugin", name)
    ensure_plugin(provider["package"])

    credentials = config.get("credentials", {})
    options = config.get("options", {})
    command = [
        "certbot",
        "certonly",
        "--non-interactive",
        "--agree-tos",
        "--email",
        email,
        "--cert-name",
        name,
        "--config-dir",
        str(LE_DIR),
        "--work-dir",
        str(DATA_DIR / "work"),
        "--logs-dir",
        str(DATA_DIR / "logs"),
        "--authenticator",
        f"dns-{plugin}",
    ]
    if load_settings()["acme_staging"]:
        command.append("--staging")
    for key, value in options.items():
        if not re.fullmatch(r"[a-zA-Z0-9-]+", key):
            raise HTTPException(422, f"Invalid DNS plugin option: {key}")
        command.extend([f"--dns-{plugin}-{key}", str(value)])
    for domain in domains:
        command.extend(["-d", domain])

    report_stage("certbot", name)
    with certbot_turn():
        credential_file, environment = prepare_credentials(provider_id, plugin, credentials)
        if credential_file is not None:
            command.extend([f"--dns-{plugin}-credentials", str(credential_file)])
        try:
            result = run_certbot(command, environment)
        finally:
            if credential_file is not None:
                credential_file.unlink(missing_ok=True)
    if result.returncode:
        log_event(name, "error", "Certbot could not issue the certificate", certbot_output(result))
        raise HTTPException(502, f"Certificate issuance failed: {result.stderr[-3000:]}")
    log_event(name, "info", "Certbot issued the certificate", certbot_output(result))

    cert_path = LE_DIR / "live" / name / CERTIFICATE_FILENAME
    key_path = LE_DIR / "live" / name / PRIVATE_KEY_FILENAME
    location = "remote" if remote_connection_id else "local"
    report_stage("copy", name)
    deliver_certificate(
        {
            "name": name,
            "location": location,
            "cert_path": cert_path,
            "key_path": key_path,
            "deploy_path": deploy_path,
            "remote_connection_id": remote_connection_id,
            "remote_deploy_path": remote_deploy_path,
        }
    )
    with db() as connection:
        [saved] = connection.execute(
            """INSERT INTO certificates
            (name, domains, cert_path, key_path, deploy_path, managed, provider_id, created_at,
             location, remote_connection_id, remote_deploy_path, remote_info)
            VALUES (%s, %s, %s, %s, %s, TRUE, %s, %s, %s, %s, %s, NULL)
            ON CONFLICT(name) DO UPDATE SET domains=excluded.domains,
                cert_path=excluded.cert_path, key_path=excluded.key_path,
                deploy_path=excluded.deploy_path, managed=TRUE, provider_id=excluded.provider_id,
                location=excluded.location, remote_connection_id=excluded.remote_connection_id,
                remote_deploy_path=excluded.remote_deploy_path, remote_info=NULL,
                pending_issue=FALSE, account_email=NULL, source_connection_id=NULL
            RETURNING id""",
            (
                name,
                json.dumps(domains),
                str(cert_path),
                str(key_path),
                deploy_path,
                provider_id,
                datetime.now(UTC).isoformat(),
                location,
                remote_connection_id,
                remote_deploy_path,
            ),
        ).fetchall()
        connection.execute(
            """INSERT INTO renewal_automations (certificate_id, enabled, created_at)
            SELECT id, TRUE, %s FROM certificates WHERE name = %s
            ON CONFLICT (certificate_id) DO UPDATE SET enabled = TRUE""",
            (datetime.now(UTC).isoformat(), name),
        )
    return run_deploy_hooks(saved["id"])


def issue_first_certificate(row: DictRow) -> list[dict[str, Any]]:
    """Issues the first certificate of one that was set up for renewal only.

    It has no Certbot state yet, so it is issued rather than renewed. Returns how the hooks went.
    """
    email = row["account_email"] or load_settings()["acme_email"]
    if not email:
        raise HTTPException(
            422, "Enter an account email, or save one under Settings > Let's Encrypt"
        )
    remote = row["location"] == "remote"
    return issue_certificate(
        row["name"],
        json.loads(row["domains"]),
        email,
        row["provider_id"],
        row["deploy_path"],
        row["remote_connection_id"] if remote else None,
        row["remote_deploy_path"] if remote else None,
    )


def host_key_name(host: str, port: int) -> str:
    return host if port == 22 else f"[{host}]:{port}"


def host_key_fingerprint(key: paramiko.PKey) -> str:
    # The same SHA256 form that `ssh-keygen -l` and OpenSSH's first-connection prompt print.
    digest = hashlib.sha256(key.asbytes()).digest()
    return "SHA256:" + base64.b64encode(digest).decode().rstrip("=")


def stored_host_key(row: DictRow) -> paramiko.PKey | None:
    if not row["host_key"]:
        return None
    entry = HostKeyEntry.from_line(f"{host_key_name(row['host'], row['port'])} {row['host_key']}")
    return entry.key if entry else None


# What paramiko says when the key exchange had not finished by the time it stopped waiting.
NO_SESSION = "No existing session"


class SshConnectError(paramiko.SSHException):
    """A connection that failed at a known step. The text says which, and what to check."""


def describe_socket_error(exc: OSError) -> str:
    if isinstance(exc, TimeoutError):
        return f"no answer within {SSH_CONNECT_TIMEOUT} s"
    if isinstance(exc, ConnectionRefusedError):
        return "refused"
    return exc.strerror or str(exc)


def resolve_addresses(host: str, port: int) -> list[tuple[Any, ...]]:
    """The addresses of a name, asking again when the DNS server could not answer just now."""
    for delay in DNS_RETRY_SECONDS:
        try:
            return socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except socket.gaierror as exc:
            if exc.errno != socket.EAI_AGAIN:
                raise
        time.sleep(delay)
    return socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)


def name_failure(host: str, exc: socket.gaierror) -> str:
    """Says whether the DNS server does not know the name or did not answer."""
    if exc.errno == socket.EAI_AGAIN:
        return (
            f"the name {host} could not be looked up, because this machine's DNS server did not "
            f"answer ({exc.strerror}). If this keeps happening, check the DNS server this machine "
            "uses, or use the machine's IP address"
        )
    return (
        f"the name {host} could not be found ({exc.strerror}). Check the spelling and that "
        "this machine's DNS knows it, or use the machine's IP address"
    )


def open_ssh_socket(host: str, port: int) -> socket.socket:
    """A TCP connection to the machine, trying each address its name has until one answers.

    paramiko's own connect gives up on the first address that neither answers nor refuses at
    once, so a name with an address that goes nowhere (a second network, an IPv6 route that is
    not there) always ended in a time-out, while `ssh` simply moves on to the next address, as
    this does.
    """
    try:
        addresses = resolve_addresses(host, port)
    except socket.gaierror as exc:
        raise SshConnectError(name_failure(host, exc)) from exc
    failures: list[str] = []
    deadline = time.monotonic() + SSH_CONNECT_TOTAL_TIMEOUT
    for family, kind, protocol, _, address in addresses:
        left = deadline - time.monotonic()
        if left <= 0:
            failures.append("out of time before the rest were tried")
            break
        try:
            sock = socket.socket(family, kind, protocol)
        except OSError as exc:
            failures.append(f"{address[0]}: {describe_socket_error(exc)}")
            continue
        sock.settimeout(min(SSH_CONNECT_TIMEOUT, left))
        try:
            sock.connect(address)
        except OSError as exc:
            sock.close()
            failures.append(f"{address[0]}: {describe_socket_error(exc)}")
            continue
        return sock
    raise SshConnectError(
        f"no connection to {host} port {port} could be opened ({'; '.join(failures)}). Check "
        "that the machine is on, that SSH listens on that port, and that nothing in between "
        "(a firewall, or Docker's network) stops this machine from reaching it"
    )


def handshake_failure(transport: paramiko.Transport | None, exc: Exception) -> SshConnectError:
    """What went wrong between connecting and logging in: the greeting or the key exchange."""
    greeting = getattr(transport, "remote_version", "")
    if not greeting:
        reason = "" if isinstance(exc, EOFError) or str(exc) == NO_SESSION else f" ({exc})"
        return SshConnectError(
            f"the machine accepted the connection but sent no SSH greeting{reason}. Something "
            "other than SSH may be listening on that port, or a firewall is holding the "
            "connection open without passing it on"
        )
    if isinstance(exc, (EOFError, ConnectionError)):
        return SshConnectError(
            f"the machine ({greeting}) closed the connection during the key exchange. A machine "
            "that limits how many logins it accepts at once, or blocks an address after failed "
            "logins, does this"
        )
    if str(exc) == NO_SESSION:
        return SshConnectError(
            f"the machine greeted us ({greeting}) but the key exchange did not finish within "
            f"{SSH_HANDSHAKE_TIMEOUT} s. A network path that drops large packets (a smaller MTU "
            "on a VPN or tunnel) does this; so does a machine that is very busy"
        )
    return SshConnectError(f"the key exchange with the machine ({greeting}) failed: {exc}")


def fetch_host_key(host: str, port: int) -> paramiko.PKey:
    try:
        with open_ssh_socket(host, port) as sock:
            transport = paramiko.Transport(sock)
            transport.banner_timeout = SSH_BANNER_TIMEOUT
            try:
                try:
                    transport.start_client(timeout=SSH_HANDSHAKE_TIMEOUT)
                    return transport.get_remote_server_key()
                except paramiko.SSHException as exc:
                    raise handshake_failure(transport, exc) from exc
            finally:
                transport.close()
    except (paramiko.SSHException, OSError) as exc:
        raise HTTPException(502, f"Could not reach {host}:{port}: {exc}") from exc


def load_remote_connection(connection_id: int) -> DictRow:
    with db() as connection:
        row = connection.execute(
            "SELECT * FROM remote_connections WHERE id = %s", (connection_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(404, REMOTE_NOT_FOUND)
    return row


def load_trusted_connection(connection_id: int) -> DictRow:
    row = load_remote_connection(connection_id)
    if not row["host_key"]:
        raise HTTPException(
            409,
            f"Test the connection to {row['name']} and trust its host key under "
            "Settings > Remote connections first",
        )
    return row


KEY_FOLDER_HELP = (
    "Set SSH_KEYS_HOST_PATH in .env to the host folder that holds the key, run make up, "
    "and choose the file again"
)


def resolve_key_file(path: str) -> Path:
    """A key file, which must be inside the mounted key folder, whatever links lead there."""
    root = os.path.realpath(SSH_KEYS_DIR)
    resolved = os.path.realpath(path)
    if not resolved.startswith(f"{root}{os.sep}"):
        raise HTTPException(
            422,
            f"A key file must be inside the mounted key folder, {SSH_KEYS_DIR}. {KEY_FOLDER_HELP}",
        )
    if not os.path.isfile(resolved):
        raise HTTPException(
            422, f"There is no key file at {path}. {KEY_FOLDER_HELP} if it is not mounted yet"
        )
    return Path(resolved)


def looks_like_private_key(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            first_line = handle.readline(200)
    except OSError:
        return False
    return first_line.startswith(b"-----BEGIN") and b"PRIVATE KEY" in first_line


OPENSSH_KEY_MAGIC = b"openssh-key-v1\0"


def key_is_encrypted(path: Path) -> bool:
    """Whether a private key file is protected by a passphrase, judged from its header only."""
    try:
        text = path.read_bytes()[:4096]
    except OSError:
        return False
    if b"ENCRYPTED" in text:
        # Old PEM keys (Proc-Type: 4,ENCRYPTED) and PKCS#8 (BEGIN ENCRYPTED PRIVATE KEY).
        return True
    if b"BEGIN OPENSSH PRIVATE KEY" not in text:
        return False
    body = b"".join(line for line in text.splitlines() if not line.startswith(b"-----"))
    try:
        # Base64 groups of four characters; cut to whole groups, the cipher name comes first.
        head = base64.b64decode(body[: len(body) // 4 * 4])
    except ValueError:
        return False
    if not head.startswith(OPENSSH_KEY_MAGIC):
        return False
    length = int.from_bytes(head[len(OPENSSH_KEY_MAGIC) :][:4], "big")
    start = len(OPENSSH_KEY_MAGIC) + 4
    return head[start : start + length] != b"none"


def find_key_files() -> list[str]:
    """The private keys in the mounted key folder, a few folders deep, for a person to choose."""
    root = os.path.realpath(SSH_KEYS_DIR)
    found: list[str] = []
    for directory, folders, filenames in os.walk(root):
        depth = directory[len(root) :].count(os.sep)
        folders[:] = sorted(folders) if depth + 1 < MAX_KEY_FOLDER_DEPTH else []
        for filename in sorted(filenames):
            path = Path(directory, filename)
            # A link to a file outside the folder is not offered, because it would be refused.
            inside = os.path.realpath(path).startswith(f"{root}{os.sep}")
            if inside and looks_like_private_key(path):
                found.append(str(path))
    return found[:MAX_KEY_FILES]


def parse_private_key(text: str, passphrase: str | None) -> paramiko.PKey:
    """A private key from its text, whichever of the supported types it is."""
    for key_class in (paramiko.Ed25519Key, paramiko.ECDSAKey, paramiko.RSAKey):
        try:
            return key_class.from_private_key(io.StringIO(text), passphrase)
        except paramiko.PasswordRequiredException:
            raise
        except paramiko.SSHException:
            continue
    raise paramiko.SSHException("the private key could not be read; check the key and passphrase")


def private_key_for(row: DictRow, secrets: dict[str, Any]) -> paramiko.PKey:
    passphrase = secrets.get("passphrase") or None
    if secrets.get("private_key"):
        return parse_private_key(secrets["private_key"], passphrase)
    return parse_private_key(resolve_key_file(row["key_path"]).read_text(), passphrase)


SLOW_LOGIN_HINT = (
    "The machine answered the login too slowly; try again, or check the machine and the "
    "network between you. If it keeps happening, use Test connection under Settings > Remote "
    "connections to see how long the login takes. A machine that looks up the name of each "
    "client before it lets them in (OpenSSH's UseDNS) is slow to log in to: turn that off there"
)
STOPPED_ANSWERING_HINT = (
    "The machine stopped answering partway through; try again, or check the machine and the "
    "network between you. Test connection under Settings > Remote connections shows which "
    "step fails"
)


def ssh_failure(name: str, exc: Exception) -> str:
    """What the person is told when a connection fails, with a hint about what to check."""
    if isinstance(exc, SshConnectError):
        return f"SSH connection to {name} failed: {exc}"
    reason = str(exc).lower()
    if isinstance(exc, paramiko.AuthenticationException):
        if "timeout" in reason:
            return f"SSH connection to {name} timed out. {SLOW_LOGIN_HINT}"
        return (
            f"{name} refused the login. Check the username and the password or key, and that "
            "the machine lets this user sign in over SSH (on OPNsense, System > Settings > "
            "Administration > Secure Shell: permit root login or use an administrator, and "
            "allow password or key login)"
        )
    if isinstance(exc, TimeoutError) or "timeout" in reason or "banner" in reason:
        return f"SSH connection to {name} timed out. {STOPPED_ANSWERING_HINT}"
    return f"SSH connection to {name} failed: {exc}"


def connection_is_alive(client: paramiko.SSHClient) -> bool:
    transport = client.get_transport()
    if transport is None or not transport.is_active():
        return False
    try:
        transport.send_ignore()
    except (paramiko.SSHException, OSError, EOFError):
        return False
    return True


@dataclass
class CachedSession:
    client: paramiko.SSHClient
    fingerprint: str
    users: int = 0
    last_used: float = 0.0
    # A retired session takes no new users and is closed once the last one is done with it.
    retired: bool = False


class SshConnectionCache:
    """Keeps one SSH connection per remote machine open while it is being used.

    Browsing folders, scanning for certificates and tracking them all talk to the same machine
    again and again; logging in anew each time is slow and is what ran into the time limits.
    Several requests share one connection, each on its own channel. A connection that has failed
    or has gone quiet is closed, and a changed connection (new host, key or password) is never
    served from an older login.

    A connection does not stay open once its use is over: closing a browse window releases it,
    work that isn't browsing closes it when it ends, and the idle time limit only covers what
    nobody released, such as a browser tab that was closed.
    """

    def __init__(self, idle_seconds: float = SSH_IDLE_SECONDS):
        self.idle_seconds = idle_seconds
        self._lock = threading.Lock()
        self._connecting: dict[int, threading.Lock] = {}
        self._sessions: dict[int, CachedSession] = {}
        # How often each machine was released, so a login that finishes after a release isn't kept.
        self._releases: dict[int, int] = {}

    def _retire(self, connection_id: int, session: CachedSession) -> bool:
        """Takes the session out of use. True when nobody is using it, so it can be closed now."""
        if self._sessions.get(connection_id) is session:
            del self._sessions[connection_id]
        session.retired = True
        return session.users == 0

    def _usable(self, connection_id: int, fingerprint: str, reuse: bool) -> CachedSession | None:
        """The cached session if it can serve this request; otherwise it is retired."""
        session = self._sessions.get(connection_id)
        if session is None:
            return None
        if reuse and session.fingerprint == fingerprint and connection_is_alive(session.client):
            return session
        if self._retire(connection_id, session):
            session.client.close()
        return None

    def _checkout(
        self,
        connection_id: int,
        fingerprint: str,
        connect: Callable[[], paramiko.SSHClient],
        reuse: bool,
    ) -> CachedSession:
        self.sweep()
        with self._lock:
            connecting = self._connecting.setdefault(connection_id, threading.Lock())
            releases = self._releases.get(connection_id, 0)
        # One login at a time per machine; everyone else waits for it and shares the result.
        with connecting:
            with self._lock:
                session = self._usable(connection_id, fingerprint, reuse)
                if session:
                    session.users += 1
                    return session
            session = CachedSession(connect(), fingerprint, users=1, retired=not reuse)
            with self._lock:
                if self._releases.get(connection_id, 0) != releases:
                    session.retired = True
                elif reuse:
                    self._sessions[connection_id] = session
            return session

    def _release(self, session: CachedSession) -> None:
        with self._lock:
            session.users -= 1
            session.last_used = time.monotonic()
            idle = session.users == 0 and session.retired
        if idle:
            session.client.close()

    def _discard(self, connection_id: int, session: CachedSession) -> None:
        with self._lock:
            self._retire(connection_id, session)

    @contextmanager
    def lease(
        self,
        connection_id: int,
        fingerprint: str,
        connect: Callable[[], paramiko.SSHClient],
        reuse: bool = True,
    ) -> Iterator[paramiko.SSHClient]:
        """Lends the machine's connection. One that fails is not lent again."""
        session = self._checkout(connection_id, fingerprint, connect, reuse)
        try:
            yield session.client
        except (paramiko.SSHException, OSError, EOFError):
            self._discard(connection_id, session)
            raise
        finally:
            self._release(session)

    def release(self, connection_id: int) -> None:
        """Closes the machine's connection now, or as soon as the requests using it are done."""
        with self._lock:
            self._releases[connection_id] = self._releases.get(connection_id, 0) + 1
            session = self._sessions.get(connection_id)
            idle = session is not None and self._retire(connection_id, session)
        if session is not None and idle:
            session.client.close()

    def close_idle(self) -> None:
        """Closes every connection that no request is using."""
        with self._lock:
            idle = [
                (connection_id, session)
                for connection_id, session in self._sessions.items()
                if session.users == 0
            ]
            for connection_id, session in idle:
                self._retire(connection_id, session)
        for _, session in idle:
            session.client.close()

    def sweep(self) -> None:
        """Closes the connections that have been idle for too long."""
        now = time.monotonic()
        with self._lock:
            expired = [
                (connection_id, session)
                for connection_id, session in self._sessions.items()
                if session.users == 0 and now - session.last_used > self.idle_seconds
            ]
            for connection_id, session in expired:
                self._retire(connection_id, session)
        # Only sessions nobody is using expire, so each can be closed here.
        for _, session in expired:
            session.client.close()

    def close_all(self) -> None:
        with self._lock:
            sessions = list(self._sessions.items())
            idle = [
                session
                for connection_id, session in sessions
                if self._retire(connection_id, session)
            ]
        for session in idle:
            session.client.close()


ssh_connections = SshConnectionCache()


def close_ssh_after_request() -> Iterator[None]:
    """For work that is over when the request is: nothing it logged in to is left open."""
    try:
        yield
    finally:
        ssh_connections.close_idle()


CLOSES_SSH = [Depends(close_ssh_after_request)]


def connection_fingerprint(row: DictRow) -> str:
    """Changes whenever anything a login depends on changes."""
    fields = ("host", "port", "username", "auth_method", "key_path", "host_key", "secrets")
    return hashlib.sha256(json.dumps([row[field] for field in fields]).encode()).hexdigest()


def open_ssh_client(row: DictRow) -> paramiko.SSHClient:
    """Logs in to a machine whose host key was trusted earlier, and no other."""
    secrets = decrypt_config(row["secrets"])
    trusted = stored_host_key(row)
    if trusted is None:
        raise HTTPException(409, f"The host key of {row['name']} has not been trusted yet")
    client = paramiko.SSHClient()
    client.get_host_keys().add(host_key_name(row["host"], row["port"]), trusted.get_name(), trusted)
    client.set_missing_host_key_policy(paramiko.RejectPolicy())
    options: dict[str, Any] = {
        "hostname": row["host"],
        "port": row["port"],
        "username": row["username"],
        # With a socket given, this is how long the key exchange may take.
        "timeout": SSH_HANDSHAKE_TIMEOUT,
        "banner_timeout": SSH_BANNER_TIMEOUT,
        "auth_timeout": SSH_AUTH_TIMEOUT,
        "allow_agent": False,
        "look_for_keys": False,
    }
    try:
        if row["auth_method"] == "password":
            options["password"] = secrets.get("password", "")
        else:
            options["pkey"] = private_key_for(row, secrets)
        options["sock"] = open_ssh_socket(row["host"], row["port"])
        connect_client(client, options)
        # A connected client always has its transport.
        cast(paramiko.Transport, client.get_transport()).set_keepalive(SSH_KEEPALIVE_SECONDS)
    except BaseException:
        client.close()
        raise
    return client


def connect_client(client: paramiko.SSHClient, options: dict[str, Any]) -> None:
    """Does the SSH handshake and login, saying which step failed when one does."""
    try:
        client.connect(**options)
    except paramiko.BadHostKeyException as exc:
        raise SshConnectError(
            "its host key is not the one that was trusted, so the login was stopped. If the "
            "machine was reinstalled or its key changed on purpose, use Forget host key under "
            "Settings > Remote connections and test the connection again; otherwise someone "
            "else may be answering at this address"
        ) from exc
    except paramiko.AuthenticationException:
        raise
    except (paramiko.SSHException, OSError, EOFError) as exc:
        transport = client.get_transport()
        if transport is not None and getattr(transport, "host_key", None) is None:
            raise handshake_failure(transport, exc) from exc
        raise


@contextmanager
def ssh_session(row: DictRow, reuse: bool = True) -> Iterator[paramiko.SSHClient]:
    """Lends an SSH connection to the machine, reusing an open one when it is still good.

    Every channel opened on it (SFTP, a command) must be closed by the caller. `reuse=False`
    logs in again and doesn't keep the connection, for testing a connection's settings.
    """
    try:
        with ssh_connections.lease(
            row["id"], connection_fingerprint(row), lambda: open_ssh_client(row), reuse
        ) as client:
            yield client
    except (paramiko.SSHException, OSError, EOFError) as exc:
        raise HTTPException(502, ssh_failure(row["name"], exc)) from exc


SHELL_LIST = (
    'cd -- "$1" || exit 3; for f in .* *; do case "$f" in .|..) continue;; esac; '
    '[ -e "$f" ] || [ -L "$f" ] || continue; if [ -d "$f" ]; then t=d; else t=f; fi; '
    'printf "%s\\0%s\\0" "$t" "$f"; done'
)
SHELL_KIND = 'if [ -d "$1" ]; then echo d; elif [ -e "$1" ]; then echo f; else exit 3; fi'
SHELL_READ = '[ -f "$1" ] || exit 3; head -c "$2" < "$1"'
SHELL_WRITE = 'umask 077; cat > "$1" || exit 1; chmod "$2" "$1"'


class ShellFile:
    """A remote file read or written with commands. A written file is sent when it is closed."""

    def __init__(self, files: "ShellFiles", path: str, writing: bool):
        self.files = files
        self.path = path
        self.writing = writing
        self.mode = 0o600
        self.written = bytearray()
        if writing:
            files.pending[path] = self

    def read(self, size: int = SHELL_OUTPUT_LIMIT) -> bytes:
        return self.files.read_file(self.path, size)

    def write(self, data: bytes) -> None:
        self.written.extend(data)

    def close(self) -> None:
        if self.writing:
            self.writing = False
            self.files.pending.pop(self.path, None)
            self.files.run(
                SHELL_WRITE, self.path, format(self.mode, "o"), stdin=bytes(self.written)
            )

    def __enter__(self) -> "ShellFile":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


class ShellFiles:
    """The few file calls the app makes, done with ordinary commands.

    Some machines have no working SFTP: the subsystem is switched off, or the user's login shell
    is a menu (OPNsense's console menu is one) that swallows it. `ls`-style commands still run
    there, so browsing, reading and copying certificates keep working. Every command is a fixed
    script that gets its paths as arguments, never pasted into the script.
    """

    def __init__(self, client: paramiko.SSHClient, timeout: float = SSH_OPERATION_TIMEOUT):
        self.client = client
        self.timeout = timeout
        self.pending: dict[str, ShellFile] = {}

    def run(self, script: str, *arguments: str, stdin: bytes | None = None) -> bytes:
        """Runs a script with `sh`. Returns its output, or raises OSError when it fails."""
        command = shlex.join(["sh", "-c", f"exec 2>/dev/null; {script}", "sh", *arguments])
        transport = self.client.get_transport()
        if transport is None:
            raise paramiko.SSHException("the connection is closed")
        channel = transport.open_session(timeout=self.timeout)
        channel.settimeout(self.timeout)
        try:
            channel.exec_command(command)  # nosec B601
            if stdin is not None:
                channel.sendall(stdin)
                channel.shutdown_write()
            output = bytearray()
            while len(output) < SHELL_OUTPUT_LIMIT and (chunk := channel.recv(32768)):
                output.extend(chunk)
            if not channel.status_event.wait(self.timeout):
                raise TimeoutError("the command did not report how it ended")
            status = channel.recv_exit_status()
        finally:
            # The connection is shared, so a channel left open would pile up on it.
            channel.close()
        if status:
            raise FileNotFoundError(status, "the command failed", arguments[0] if arguments else "")
        return bytes(output)

    def check(self) -> None:
        """Makes sure commands run here, and not a menu or a locked-down shell."""
        if self.run("echo ok").strip() != b"ok":
            raise paramiko.SSHException("commands do not run as expected")

    def normalize(self, path: str) -> str:
        return self.run('cd -- "$1" && pwd -P', path).decode("utf-8", "replace").rstrip("\n")

    def listdir_attr(self, path: str) -> list[paramiko.SFTPAttributes]:
        parts = self.run(SHELL_LIST, path).split(b"\0")
        attributes = []
        for kind, name in zip(parts[0::2], parts[1::2], strict=False):
            attribute = paramiko.SFTPAttributes()
            attribute.filename = name.decode("utf-8", "replace")
            attribute.st_mode = (stat.S_IFDIR | 0o755) if kind == b"d" else (stat.S_IFREG | 0o644)
            attributes.append(attribute)
        return attributes

    def stat(self, path: str) -> paramiko.SFTPAttributes:
        attribute = paramiko.SFTPAttributes()
        directory = self.run(SHELL_KIND, path).strip() == b"d"
        attribute.st_mode = (stat.S_IFDIR | 0o755) if directory else (stat.S_IFREG | 0o644)
        return attribute

    def read_file(self, path: str, size: int) -> bytes:
        return self.run(SHELL_READ, path, str(size))

    def open(self, path: str, mode: str = "rb") -> ShellFile:
        return ShellFile(self, path, writing="w" in mode)

    def chmod(self, path: str, mode: int) -> None:
        if path in self.pending:
            self.pending[path].mode = mode
        else:
            self.run('chmod "$2" "$1"', path, format(mode, "o"))

    def mkdir(self, path: str, mode: int = 0o777) -> None:
        self.run('mkdir -m "$2" -- "$1"', path, format(mode, "o"))

    def posix_rename(self, source: str, destination: str) -> None:
        self.run('mv -f -- "$1" "$2"', source, destination)

    def symlink(self, target: str, path: str) -> None:
        self.run('ln -s -- "$1" "$2"', target, path)

    def close(self) -> None:
        """Nothing stays open: each command has a channel of its own."""

    def __enter__(self) -> "ShellFiles":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


RemoteFiles = paramiko.SFTPClient | ShellFiles
# Connections whose machine has no working SFTP, so its files are reached with commands.
without_sftp: "weakref.WeakSet[paramiko.SSHClient]" = weakref.WeakSet()
SFTP_FAILURES = (paramiko.SSHException, SFTPError, EOFError, TimeoutError)


def start_sftp(client: paramiko.SSHClient, timeout: float) -> paramiko.SFTPClient:
    """An SFTP channel that gives up quickly if the machine never starts SFTP."""
    transport = client.get_transport()
    if transport is None:
        raise paramiko.SSHException("the connection is closed")
    channel = transport.open_session(timeout=SFTP_START_TIMEOUT)
    channel.settimeout(SFTP_START_TIMEOUT)
    try:
        channel.invoke_subsystem("sftp")
        sftp = paramiko.SFTPClient(channel)
    except BaseException:
        channel.close()
        raise
    # Requests after the handshake may take longer, but still give up instead of hanging.
    channel.settimeout(timeout)
    return sftp


def open_sftp(client: paramiko.SSHClient, timeout: float = SSH_OPERATION_TIMEOUT) -> RemoteFiles:
    """File access to the machine: SFTP, or commands when it has no working SFTP."""
    if client not in without_sftp:
        try:
            return start_sftp(client, timeout)
        except SFTP_FAILURES as sftp_failure:
            files = ShellFiles(client, timeout)
            try:
                files.check()
            except (*SFTP_FAILURES, OSError) as shell_failure:
                raise paramiko.SSHException(
                    f"SFTP does not work on the machine ({sftp_failure or 'no answer'}) and it "
                    f"would not run commands either ({shell_failure or 'no answer'}). Switch "
                    "SFTP on, or give this user a normal login shell such as /bin/sh"
                ) from sftp_failure
            without_sftp.add(client)
            return files
    return ShellFiles(client, timeout)


def make_remote_directories(sftp: RemoteFiles, directory: str) -> None:
    current = ""
    for part in directory.strip("/").split("/"):
        current = f"{current}/{part}"
        try:
            sftp.stat(current)
        except FileNotFoundError:
            sftp.mkdir(current, 0o755)


def certificate_sources(
    cert_path: Path, key_path: Path, all_files: bool = False
) -> list[tuple[Path, str]]:
    """The files a delivery writes: fullchain and key, plus Certbot's cert and chain on request."""
    sources = [(cert_path, CERTIFICATE_FILENAME), (key_path, PRIVATE_KEY_FILENAME)]
    if all_files:
        sources.extend((cert_path.parent / name, name) for name in EXTRA_CERTIFICATE_FILENAMES)
    return sources


def file_mode(filename: str) -> int:
    return 0o600 if filename == PRIVATE_KEY_FILENAME else 0o644


def remote_write_refused(row: DictRow, directory: str) -> HTTPException:
    """A machine that let us log in but not write: said so, not blamed on the connection.

    Errors on the file calls are raised inside `ssh_session`, which words every OSError as a
    failed connection, so "[Errno 13] Permission denied" used to read like a failed login.
    """
    name, user = row["name"], row["username"]
    return HTTPException(
        502,
        f"Logged in to {name} as {user}, but {name} would not let {user} write to {directory} "
        f"(permission denied). Being an administrator in a machine's web interface does not "
        f"make its SSH login able to write everywhere: OPNsense, for one, keeps its certificate "
        f"folders under /var/etc/acme-client owned by root. Connect as a user that may write "
        f"there (on OPNsense that is root, with permit root login turned on under System > "
        f"Settings > Administration > Secure Shell), or choose a folder {user} owns",
    )


def deploy_remote_certificate(
    connection_id: int,
    directory: str,
    cert_path: Path,
    key_path: Path,
    all_files: bool = False,
) -> None:
    """Copies the certificate and key to a directory on another machine over SFTP (SSH).

    SFTP rides on the same encrypted, host-key-checked SSH connection, so nothing is sent in the
    clear and there is no shell involved. Each file is written under a temporary name with its
    final permissions and then renamed, so a reader never sees a half-written file.
    """
    files = []
    for source, filename in certificate_sources(cert_path, key_path, all_files):
        if not source.is_file():
            raise HTTPException(500, f"Certificate file is missing: {source}")
        files.append((source.read_bytes(), filename, file_mode(filename)))
    row = load_trusted_connection(connection_id)
    with ssh_session(row) as client, open_sftp(client) as sftp:
        try:
            make_remote_directories(sftp, directory)
            for contents, filename, mode in files:
                temporary = f"{directory.rstrip('/')}/.{filename}.{uuid.uuid4().hex}.tmp"
                with sftp.open(temporary, "wb") as handle:
                    sftp.chmod(temporary, mode)
                    handle.write(contents)
                sftp.posix_rename(temporary, f"{directory.rstrip('/')}/{filename}")
        except PermissionError as exc:
            raise remote_write_refused(row, directory) from exc


def read_remote_certificate(connection_id: int, remote_path: str) -> dict[str, str]:
    certificate = load_remote_certificate(connection_id, remote_path)
    return certificate_summary(certificate)


def load_remote_certificate(connection_id: int, remote_path: str) -> x509.Certificate:
    if not re.fullmatch(REMOTE_PATH_PATTERN, remote_path):
        raise HTTPException(422, "The certificate path on the remote machine must be absolute")
    with ssh_session(load_trusted_connection(connection_id)) as client, open_sftp(client) as sftp:
        try:
            with sftp.open(remote_path, "rb") as handle:
                contents = handle.read(1_000_000)
        except TimeoutError:
            raise
        except OSError as exc:
            raise HTTPException(422, f"Could not read {remote_path} on the remote machine") from exc
    try:
        return x509.load_pem_x509_certificate(contents)
    except ValueError as exc:
        raise HTTPException(422, "The remote file is not a valid PEM certificate") from exc


def deliver_certificate(target: Mapping[str, Any]) -> None:
    """Copies a renewed certificate to its optional destination: a local or a remote directory."""
    cert_path, key_path = Path(target["cert_path"]), Path(target["key_path"])
    remote = target.get("location") == "remote"
    destination = target["remote_deploy_path"] if remote else target["deploy_path"]
    try:
        if remote:
            deploy_remote_certificate(
                target["remote_connection_id"], destination, cert_path, key_path
            )
        else:
            deploy_certificate(cert_path, key_path, destination)
    except Exception as exc:
        log_event(
            target["name"],
            "error",
            f"Could not copy the certificate to {destination}",
            failure_text(exc),
        )
        raise
    if destination:
        where = f"{destination} on the remote machine" if remote else destination
        log_event(target["name"], "info", f"Copied the certificate to {where}")


def deploy_certificate(
    cert_path: Path, key_path: Path, destination: str | None, all_files: bool = False
) -> None:
    if not destination:
        return
    target_dir = Path(destination)
    target_dir.mkdir(parents=True, exist_ok=True)
    for source, filename in certificate_sources(cert_path, key_path, all_files):
        if not source.is_file():
            raise HTTPException(500, f"Certificate file is missing: {source}")
        destination_file = target_dir / filename
        target_file = (
            destination_file.resolve(strict=True)
            if destination_file.is_symlink()
            else destination_file
        )
        with tempfile.NamedTemporaryFile(dir=target_file.parent, delete=False) as temporary:
            temporary_path = Path(temporary.name)
        shutil.copyfile(source, temporary_path)
        temporary_path.chmod(file_mode(filename))
        temporary_path.replace(target_file)


COMMANDS_OFF = (
    "Remote commands are switched off. Turn them on under Settings > Deployment to use this hook"
)
DEPLOY_DIRECTORY_ERROR = "A local directory must be inside the mounted deployment directory"


def resolve_deploy_directory(path: str) -> Path:
    """A local hook directory, which must resolve inside the mounted deployment directory."""
    try:
        root = os.path.realpath(DEPLOY_DIR, strict=True)
    except (OSError, RuntimeError) as exc:
        raise HTTPException(422, "The mounted deployment directory is unavailable") from exc
    resolved = os.path.realpath(path)
    if os.path.commonpath((root, resolved)) != root:
        raise HTTPException(422, DEPLOY_DIRECTORY_ERROR)
    return Path(resolved)


def link_local_certificate(directory: Path, target_directory: str, filenames: list[str]) -> None:
    """Points each file in `directory` at the same-named file in `target_directory`.

    The target is a path as the consumer of the link sees it (a host path, for a mounted
    directory), so it is not looked up here. A link is made under a temporary name and renamed
    into place, so a reader never finds the link missing.
    """
    directory.mkdir(parents=True, exist_ok=True)
    for filename in filenames:
        temporary = directory / f".{filename}.{uuid.uuid4().hex}.tmp"
        temporary.symlink_to(f"{target_directory.rstrip('/')}/{filename}")
        temporary.replace(directory / filename)


def link_remote_certificate(
    connection_id: int, directory: str, target_directory: str, filenames: list[str]
) -> None:
    """Creates the same links on another machine over SFTP, once the files they name exist."""
    row = load_trusted_connection(connection_id)
    with ssh_session(row) as client, open_sftp(client) as sftp:
        try:
            make_remote_directories(sftp, directory)
            for filename in filenames:
                target = f"{target_directory.rstrip('/')}/{filename}"
                try:
                    sftp.stat(target)
                except OSError as exc:
                    raise HTTPException(
                        422,
                        f"{target} does not exist on the remote machine yet; copy the files first",
                    ) from exc
                temporary = f"{directory.rstrip('/')}/.{filename}.{uuid.uuid4().hex}.tmp"
                sftp.symlink(target, temporary)
                sftp.posix_rename(temporary, f"{directory.rstrip('/')}/{filename}")
        except PermissionError as exc:
            raise remote_write_refused(row, directory) from exc


def run_remote_command(connection_id: int, command: str, timeout: int) -> str:
    """Runs a command on another machine over SSH; returns its trimmed output or raises."""
    with ssh_session(load_trusted_connection(connection_id)) as client:
        # The command is the administrator's own saved hook, run only on a connection they chose
        # and only once they switch remote commands on in the settings.
        _, stdout, stderr = client.exec_command(command, timeout=timeout)  # nosec B601
        channel = stdout.channel
        try:
            output = (stdout.read() + stderr.read()).decode("utf-8", "replace").strip()
            if not channel.status_event.wait(timeout):
                raise TimeoutError("the command did not report how it ended")
            status = channel.recv_exit_status()
        finally:
            # The connection is shared, so a channel left open would pile up on it.
            channel.close()
    output = output[-HOOK_OUTPUT_LIMIT:]
    if status:
        raise HTTPException(502, f"The command exited with status {status}. {output}".strip())
    return output


def run_hook_action(hook: Mapping[str, Any], certificate: Mapping[str, Any]) -> str:
    """Does what one hook says and describes it in a sentence. Raises when it fails."""
    settings = load_settings()
    connection_id = hook["remote_connection_id"]
    if hook["kind"] == "command":
        if not settings["allow_remote_commands"]:
            raise HTTPException(409, COMMANDS_OFF)
        output = run_remote_command(
            connection_id, hook["command"], settings["hook_timeout_seconds"]
        )
        return f"Command finished. {output}".strip()
    cert_path, key_path = Path(certificate["cert_path"]), Path(certificate["key_path"])
    filenames = [name for _, name in certificate_sources(cert_path, key_path, hook["all_files"])]
    directory = hook["directory"]
    if hook["kind"] == "copy":
        if connection_id is None:
            deploy_certificate(
                cert_path, key_path, str(resolve_deploy_directory(directory)), hook["all_files"]
            )
        else:
            deploy_remote_certificate(
                connection_id, directory, cert_path, key_path, hook["all_files"]
            )
        return f"Copied {len(filenames)} files to {directory}"
    if connection_id is None:
        link_local_certificate(
            resolve_deploy_directory(directory), hook["link_target_directory"], filenames
        )
    else:
        link_remote_certificate(connection_id, directory, hook["link_target_directory"], filenames)
    return f"Linked {len(filenames)} files in {directory}"


def run_deploy_hooks(
    certificate_id: uuid.UUID, only_hook_id: int | None = None
) -> list[dict[str, Any]]:
    """Runs a managed certificate's enabled hooks in order (or just one), recording each outcome.

    One failing hook doesn't stop the others; each result says what happened.
    """
    with db() as connection:
        certificate = connection.execute(
            "SELECT * FROM certificates WHERE id = %s AND managed", (certificate_id,)
        ).fetchone()
        if only_hook_id is None:
            hooks = connection.execute(
                """SELECT deploy_hooks.* FROM deploy_hooks
                JOIN hook_assignments ON hook_assignments.hook_id = deploy_hooks.id
                WHERE hook_assignments.certificate_id = %s AND deploy_hooks.enabled
                ORDER BY deploy_hooks.id""",
                (certificate_id,),
            ).fetchall()
        else:
            hooks = connection.execute(
                """SELECT deploy_hooks.* FROM deploy_hooks
                JOIN hook_assignments ON hook_assignments.hook_id = deploy_hooks.id
                WHERE hook_assignments.certificate_id = %s AND deploy_hooks.id = %s""",
                (certificate_id, only_hook_id),
            ).fetchall()
    if certificate is None:
        return []
    if hooks:
        report_stage("hooks", certificate["name"])
    results = []
    for hook in hooks:
        report_line(f'Running the hook "{hook["name"]}"')
        try:
            status, detail = "ok", run_hook_action(hook, certificate)
        except HTTPException as exc:
            status, detail = "failed", str(exc.detail)
        except Exception as exc:
            # The raw error can carry paths or command output, so it goes to the server log only.
            print(f"Hook {hook['name']} for {certificate['name']} failed: {exc}", flush=True)
            status, detail = "failed", "The hook failed. See the server log for details."
        detail = detail[:HOOK_OUTPUT_LIMIT]
        log_event(
            certificate["name"],
            "info" if status == "ok" else "error",
            f'Hook "{hook["name"]}" {"worked" if status == "ok" else "failed"}',
            detail,
        )
        with db() as connection:
            connection.execute(
                "UPDATE hook_assignments SET last_run_at = %s, last_status = %s, "
                "last_detail = %s WHERE hook_id = %s AND certificate_id = %s",
                (datetime.now(UTC).isoformat(), status, detail, hook["id"], certificate_id),
            )
        results.append({"id": hook["id"], "name": hook["name"], "status": status, "detail": detail})
    return results


def run_renewal(row: DictRow, force: bool = False) -> subprocess.CompletedProcess[str]:
    certificate = dict(row)
    with db() as connection:
        provider = connection.execute(
            "SELECT * FROM providers WHERE id = %s", (certificate["provider_id"],)
        ).fetchone()
    if provider is None:
        raise HTTPException(409, f"DNS provider for {certificate['name']} is missing")
    report_stage("plugin", certificate["name"])
    ensure_plugin(provider["package"])
    config = decrypt_config(provider["config"])
    command = [
        "certbot",
        "renew",
        "--non-interactive",
        "--cert-name",
        certificate["name"],
        "--config-dir",
        str(LE_DIR),
        "--work-dir",
        str(DATA_DIR / "work"),
        "--logs-dir",
        str(DATA_DIR / "logs"),
    ]
    if force:
        # Certbot waits up to eight minutes before a renewal that nobody is typing at, which
        # spreads scheduled renewals out but leaves a person who asked for one waiting.
        command.extend(["--force-renewal", "--no-random-sleep-on-renew"])
    report_stage("certbot", certificate["name"])
    with certbot_turn():
        credential_file, environment = prepare_credentials(
            provider["id"], provider["plugin"], config.get("credentials", {})
        )
        try:
            return run_certbot(command, environment)
        finally:
            if credential_file is not None:
                credential_file.unlink(missing_ok=True)


def record_renewal(name: str, result: subprocess.CompletedProcess[str]) -> bool:
    """Logs how a Certbot renewal went and says whether it worked."""
    if result.returncode:
        log_event(name, "error", "Certbot could not renew the certificate", certbot_output(result))
        return False
    log_event(name, "info", "Certbot renewed the certificate", certbot_output(result))
    return True


def refresh_remote_certificate(row: DictRow) -> None:
    connection_id = (
        row["source_connection_id"] if row["pending_issue"] else row["remote_connection_id"]
    )
    summary = read_remote_certificate(connection_id, row["cert_path"])
    with db() as connection:
        connection.execute(
            "UPDATE certificates SET remote_info = %s WHERE id = %s",
            (json.dumps(summary), row["id"]),
        )


def remote_certificates_to_check() -> list[DictRow]:
    """The tracked certificates read from another machine, with that machine's id and name."""
    with db() as connection:
        return connection.execute(
            """SELECT certificates.*, remote_connections.id AS machine_id,
                remote_connections.name AS machine_name
            FROM certificates
            LEFT JOIN remote_connections ON remote_connections.id = CASE
                WHEN certificates.pending_issue THEN certificates.source_connection_id
                ELSE certificates.remote_connection_id END
            WHERE (certificates.location = 'remote' AND NOT certificates.managed)
                OR (certificates.pending_issue
                    AND certificates.source_connection_id IS NOT NULL)
            ORDER BY certificates.name"""
        ).fetchall()


def log_unread(name: str, exc: Exception) -> None:
    log_event(
        name,
        "warning",
        "Could not read the certificate on its remote machine",
        failure_text(exc),
    )


def log_unreachable(rows: list[DictRow], exc: HTTPException) -> None:
    """One warning for a machine that can't be reached, however many certificates are on it."""
    if len(rows) == 1:
        log_unread(rows[0]["name"], exc)
        return
    names = ", ".join(row["name"] for row in rows)
    log_event(
        rows[0]["machine_name"],
        "warning",
        f"Could not read {len(rows)} certificates on this machine",
        f"{exc.detail}\nNot read: {names}",
    )


def check_remote_certificate(
    row: DictRow, unreachable: dict[int, tuple[HTTPException, list[DictRow]]]
) -> None:
    """Reads one certificate again, noting its machine if that could not be reached."""
    try:
        refresh_remote_certificate(row)
    except Exception as exc:
        print(f"Could not check {row['name']} on its remote machine: {exc}", flush=True)
        if isinstance(exc, HTTPException) and exc.status_code == 502:
            unreachable[row["machine_id"]] = (exc, [row])
        else:
            log_unread(row["name"], exc)


def refresh_remote_certificates(
    only: set[uuid.UUID] | None = None, last_try: bool = True
) -> set[uuid.UUID]:
    """Re-reads the expiry of the imported certificates that live on other machines.

    A machine that can't be reached is tried once, not once for each of its certificates, and
    theirs are returned so that they can be tried again. Only the last try logs a warning.
    """
    unreachable: dict[int, tuple[HTTPException, list[DictRow]]] = {}
    for row in remote_certificates_to_check():
        if only is not None and row["id"] not in only:
            continue
        if row["machine_id"] in unreachable:
            unreachable[row["machine_id"]][1].append(row)
        else:
            check_remote_certificate(row, unreachable)
    if last_try:
        for exc, rows in unreachable.values():
            log_unreachable(rows, exc)
    return {row["id"] for _, rows in unreachable.values() for row in rows}


async def retry_remote_checks(unread: set[uuid.UUID]) -> None:
    """Tries the certificates of unreachable machines again, a while later each time."""
    for attempt, delay in enumerate(REMOTE_CHECK_RETRY_SECONDS, start=1):
        if not unread:
            return
        await asyncio.sleep(delay)
        last_try = attempt == len(REMOTE_CHECK_RETRY_SECONDS)
        unread = await asyncio.to_thread(refresh_remote_certificates, unread, last_try)
        await asyncio.to_thread(ssh_connections.close_idle)


def renew_due_certificates() -> set[uuid.UUID]:
    """Renews what is due and re-reads remote certificates; returns those that were unreachable."""
    with db() as connection:
        rows = connection.execute(
            """SELECT certificates.* FROM certificates
            JOIN renewal_automations
                ON renewal_automations.certificate_id = certificates.id
            WHERE certificates.managed AND renewal_automations.enabled"""
        ).fetchall()
    renew_before_days = load_settings()["renew_before_days"]
    for row in rows:
        details = certificate_details(row)
        if details["days_left"] is None:
            if row["pending_issue"]:
                log_event(
                    row["name"],
                    "warning",
                    "Automatic renewal is waiting: the existing certificate can't be read",
                )
            continue
        if details["days_left"] > renew_before_days:
            continue
        log_event(row["name"], "info", f"Renewing automatically: {details['days_left']} days left")
        try:
            if row["pending_issue"]:
                issue_first_certificate(row)
                continue
            result = run_renewal(row)
            if not record_renewal(row["name"], result):
                print(f"Renewal failed for {row['name']}: {result.stderr[-1000:]}", flush=True)
                continue
            deliver_certificate(row)
            run_deploy_hooks(row["id"])
        except Exception as exc:
            print(f"Renewal failed for {row['name']}: {exc}", flush=True)
            log_event(row["name"], "error", "Automatic renewal failed", failure_text(exc))
    unread = refresh_remote_certificates(last_try=False)
    ssh_connections.close_idle()
    prune_logs()
    return unread


async def renewal_loop() -> None:
    while True:
        try:
            await retry_remote_checks(await asyncio.to_thread(renew_due_certificates))
        except Exception as exc:
            print(f"Renewal check failed: {exc}", flush=True)
        await asyncio.sleep(6 * 60 * 60)


async def ssh_cleanup_loop() -> None:
    """Closes SSH connections that have gone unused, so none is left open on a quiet system."""
    while True:
        await asyncio.sleep(SSH_IDLE_SECONDS / 3)
        await asyncio.to_thread(ssh_connections.sweep)


@asynccontextmanager
async def lifespan(_: FastAPI):
    if await asyncio.to_thread(setup_state) == "needs_account":
        setup_gate.ensure_code()
    tasks = [asyncio.create_task(renewal_loop()), asyncio.create_task(ssh_cleanup_loop())]
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await asyncio.to_thread(ssh_connections.close_all)


app = FastAPI(title="LetsRenew", version=APP_VERSION, lifespan=lifespan)


@app.exception_handler(CredentialsUnreadable)
async def credentials_unreadable(_request: Request, _exc: CredentialsUnreadable) -> JSONResponse:
    return JSONResponse({"detail": "Could not decrypt saved provider credentials"}, status_code=500)


@app.middleware("http")
async def authenticate(request: Request, call_next):
    public_auth_paths = {
        "/api/login",
        "/api/setup/status",
        "/api/setup/verify",
        "/api/setup/account",
        "/api/passkeys/authentication/options",
        "/api/passkeys/authentication/verify",
    }
    if request.url.path in public_auth_paths or not request.url.path.startswith("/api/"):
        return await call_next(request)
    authorization = request.headers.get("authorization", "")
    if not authorization.startswith("Bearer "):
        return unauthorized()
    supplied = authorization.removeprefix("Bearer ")
    if not await to_thread.run_sync(session_is_valid, supplied):
        return unauthorized()
    return await call_next(request)


def unauthorized() -> JSONResponse:
    return JSONResponse({"detail": "Authentication required"}, status_code=401)


USERNAME_PATTERN = r"^[A-Za-z0-9._-]+$"


class LoginInput(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=1024)


class PasswordChangeInput(BaseModel):
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=12, max_length=1024)


class PasskeyRegistrationInput(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    credential: dict[str, Any]


class PasskeyAuthenticationInput(BaseModel):
    credential: dict[str, Any]


class ProviderInput(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    plugin: str = Field(pattern=r"^[a-z0-9-]+$")
    package: str = Field(pattern=r"^[A-Za-z0-9_.-]+$")
    credentials: dict[str, str] = {}
    options: dict[str, str] = {}


REMOTE_PATH_PATTERN = r"^/[^\x00]*$"
# Loads a certificate that Let's Renew renews itself; the id is the only parameter.
MANAGED_CERTIFICATE_SQL = "SELECT * FROM certificates WHERE id = %s AND managed"


class CertificateSourceInput(BaseModel):
    # A local certificate is a path inside the mounted certificate directory; a remote one is a
    # path on the machine behind `remote_connection_id`.
    cert_path: str
    location: Literal["local", "remote"] = "local"
    remote_connection_id: int | None = None


class ImportInput(CertificateSourceInput):
    name: str = Field(min_length=1, max_length=100)
    key_path: str | None = None
    deploy_path: str | None = None


class IssueInput(BaseModel):
    name: str = Field(min_length=1, max_length=100, pattern=r"^[a-zA-Z0-9.-]+$")
    domains: list[str] = Field(min_length=1)
    # Falls back to the account email in the settings.
    email: str | None = None
    provider_id: int
    deploy_path: str | None = None
    # Deploys the certificate where the container's nginx picks it up, so Let's Renew serves
    # HTTPS with a certificate that it issues and renews itself.
    serve_app: bool = False
    # A remote certificate is issued here and copied to a directory on another machine over SFTP
    # each time it is issued or renewed.
    location: Literal["local", "remote"] = "local"
    remote_connection_id: int | None = None
    remote_deploy_path: str | None = Field(
        default=None, max_length=1024, pattern=REMOTE_PATH_PATTERN
    )


class AutomationUpdateInput(BaseModel):
    enabled: bool


def resolve_certificate_path(path: str) -> Path:
    try:
        certificate_root = os.path.realpath(CERTIFICATES_DIR, strict=True)
        resolved_path = os.path.realpath(path, strict=True)
    except (OSError, RuntimeError) as exc:
        raise HTTPException(
            422, "Certificate paths must resolve inside the mounted certificate directory"
        ) from exc
    if not resolved_path.startswith(f"{certificate_root}{os.sep}"):
        raise HTTPException(
            422, "Certificate paths must resolve inside the mounted certificate directory"
        )
    return Path(resolved_path)


# A hash to check when the username is unknown, so a wrong name takes as long as a wrong password.
DECOY_PASSWORD_HASH = hash_password(secrets.token_urlsafe(16))
LOGIN_FAILED = "Incorrect username or password"


def same_username(first: str, second: str) -> bool:
    return hmac.compare_digest(first.casefold().encode(), second.casefold().encode())


@app.post("/api/login", responses={401: {"description": LOGIN_FAILED}})
def login(data: LoginInput):
    with db() as connection:
        account = connection.execute(
            "SELECT username, password_hash FROM admin_account WHERE id = %s",
            (ADMIN_ACCOUNT_ID,),
        ).fetchone()
        stored_hash = account["password_hash"] if account else DECOY_PASSWORD_HASH
        password_ok = verify_password(data.password, stored_hash)
        if (
            account is None
            or not password_ok
            or not same_username(data.username, account["username"])
        ):
            raise HTTPException(401, LOGIN_FAILED)
        token = issue_session(connection)
    return {"token": token}


SETUP_NOT_AVAILABLE = "Setup is not available"
SETUP_TOKEN_HEADER = "x-setup-token"
LETSENCRYPT_DIRECTORIES = {
    False: "https://acme-v02.api.letsencrypt.org/directory",
    True: "https://acme-staging-v02.api.letsencrypt.org/directory",
}


def setup_state() -> Literal["needs_account", "in_progress", "complete"]:
    """Where first-run setup stands: no account yet, an account but unfinished, or done."""
    with db() as connection:
        account = connection.execute(
            "SELECT setup_completed FROM admin_account WHERE id = %s", (ADMIN_ACCOUNT_ID,)
        ).fetchone()
    if account is None:
        return "needs_account"
    return "complete" if account["setup_completed"] else "in_progress"


def require_setup_state(*allowed: str) -> None:
    """Setup routes are not there once setup has moved past the step they belong to."""
    if setup_state() not in allowed:
        raise HTTPException(404, SETUP_NOT_AVAILABLE)


@app.get("/api/setup/status")
def setup_status():
    """What the sign-in page needs to know: is the first-run wizard still to be done?"""
    state = setup_state()
    if state == "needs_account":
        setup_gate.ensure_code()
    return {"state": state}


class SetupCodeInput(BaseModel):
    code: str = Field(min_length=1, max_length=64)


@app.post(
    "/api/setup/verify",
    responses={
        401: {"description": "The setup code is not right"},
        404: {"description": SETUP_NOT_AVAILABLE},
    },
)
def verify_setup_code(data: SetupCodeInput):
    """Trades the one-time code from the container's log for a pass to create the account."""
    require_setup_state("needs_account")
    token, replaced = setup_gate.verify_code(data.code)
    if token is None:
        raise HTTPException(
            401,
            "Too many wrong codes. A new code was printed in the container's log"
            if replaced
            else "That is not the setup code. Copy it from the container's log",
        )
    return {"setup_token": token}


class SetupAccountInput(BaseModel):
    username: str = Field(min_length=3, max_length=32, pattern=USERNAME_PATTERN)
    password: str = Field(min_length=12, max_length=1024)


@app.post(
    "/api/setup/account",
    responses={
        401: {"description": "The setup pass is missing or has expired"},
        404: {"description": SETUP_NOT_AVAILABLE},
    },
)
def create_setup_account(data: SetupAccountInput, request: Request):
    """Creates the administrator account, once, and signs in as it."""
    require_setup_state("needs_account")
    if not setup_gate.accepts(request.headers.get(SETUP_TOKEN_HEADER, "")):
        raise HTTPException(401, "Enter the setup code again")
    with db() as connection:
        created = connection.execute(
            """INSERT INTO admin_account (id, password_hash, user_handle, username, setup_completed)
            VALUES (%s, %s, %s, %s, FALSE) ON CONFLICT (id) DO NOTHING RETURNING id""",
            (
                ADMIN_ACCOUNT_ID,
                hash_password(data.password),
                secrets.token_bytes(32),
                data.username,
            ),
        ).fetchone()
        if created is None:
            raise HTTPException(404, SETUP_NOT_AVAILABLE)
        token = issue_session(connection)
    setup_gate.close()
    return {"token": token}


class SetupLetsEncryptInput(BaseModel):
    email: str = Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    staging: bool = False


def fetch_acme_directory(url: str) -> dict[str, Any]:
    """Reads Let's Encrypt's public directory, which says where its account service is."""
    if url not in LETSENCRYPT_DIRECTORIES.values():
        raise ValueError("Unexpected Let's Encrypt address")
    # The address is one of the two constants above, so it is always an https address.
    with urllib.request.urlopen(url, timeout=10) as reply:  # nosec B310
        return json.load(reply)


@app.post(
    "/api/setup/letsencrypt/test",
    responses={
        404: {"description": SETUP_NOT_AVAILABLE},
        502: {"description": "Let's Encrypt could not be reached from the container"},
    },
)
def test_letsencrypt(data: SetupLetsEncryptInput):
    """Checks that the container can reach Let's Encrypt, and shows the terms to agree to."""
    require_setup_state("in_progress")
    url = LETSENCRYPT_DIRECTORIES[data.staging]
    try:
        directory = fetch_acme_directory(url)
    except (OSError, ValueError) as exc:
        raise HTTPException(
            502, f"Could not reach Let's Encrypt: {exc}. Check the container's network"
        ) from exc
    meta = directory.get("meta") if isinstance(directory, dict) else None
    terms = meta.get("termsOfService") if isinstance(meta, dict) else None
    return {
        "status": "ok",
        "server": "staging" if data.staging else "production",
        "terms_of_service": terms if isinstance(terms, str) else None,
    }


@app.post("/api/setup/complete", responses={404: {"description": SETUP_NOT_AVAILABLE}})
def complete_setup():
    """Ends setup for good: from here the setup routes answer 404, whoever asks."""
    require_setup_state("in_progress")
    with db() as connection:
        connection.execute(
            "UPDATE admin_account SET setup_completed = TRUE WHERE id = %s", (ADMIN_ACCOUNT_ID,)
        )
    return {"state": "complete"}


@app.post(
    "/api/passkeys/authentication/options",
    responses={400: {"description": "Passkeys require the app's HTTPS origin"}},
)
def passkey_authentication_options(request: Request):
    relying_party_id, _ = passkey_context(request)
    options = generate_authentication_options(
        rp_id=relying_party_id,
        user_verification=UserVerificationRequirement.REQUIRED,
    )
    with db() as connection:
        connection.execute("DELETE FROM passkey_challenges WHERE expires_at <= CURRENT_TIMESTAMP")
        connection.execute(
            """INSERT INTO passkey_challenges (challenge, purpose, expires_at)
            VALUES (%s, 'authentication', CURRENT_TIMESTAMP + INTERVAL '5 minutes')""",
            (options.challenge,),
        )
    return json.loads(options_to_json(options))


@app.post(
    "/api/passkeys/authentication/verify",
    responses={
        400: {"description": "The passkey challenge or response is invalid"},
        401: {"description": PASSKEY_AUTHENTICATION_FAILED},
    },
)
def verify_passkey_authentication(data: PasskeyAuthenticationInput, request: Request):
    relying_party_id, expected_origin = passkey_context(request)
    challenge = passkey_challenge(data.credential, "authentication")
    credential_id = data.credential.get("rawId") or data.credential.get("id")
    if not isinstance(credential_id, str):
        raise HTTPException(401, PASSKEY_AUTHENTICATION_FAILED)
    decoded_credential_id = decode_base64url(credential_id)
    with db() as connection:
        stored_credential = connection.execute(
            "SELECT credential_id, public_key, sign_count FROM passkeys WHERE credential_id = %s",
            (decoded_credential_id,),
        ).fetchone()
        account = connection.execute(
            "SELECT user_handle FROM admin_account WHERE id = %s",
            (ADMIN_ACCOUNT_ID,),
        ).fetchone()
    if stored_credential is None or account is None:
        raise HTTPException(401, PASSKEY_AUTHENTICATION_FAILED)
    response_data = data.credential.get("response")
    user_handle = response_data.get("userHandle") if isinstance(response_data, dict) else None
    if user_handle and decode_base64url(user_handle) != bytes(account["user_handle"]):
        raise HTTPException(401, PASSKEY_AUTHENTICATION_FAILED)
    try:
        verification = verify_authentication_response(
            credential=data.credential,
            expected_challenge=challenge,
            expected_rp_id=relying_party_id,
            expected_origin=expected_origin,
            credential_public_key=bytes(stored_credential["public_key"]),
            credential_current_sign_count=stored_credential["sign_count"],
            require_user_verification=True,
        )
    except (InvalidAuthenticationResponse, TypeError, ValueError) as exc:
        raise HTTPException(401, PASSKEY_AUTHENTICATION_FAILED) from exc
    with db() as connection:
        connection.execute(
            "UPDATE passkeys SET sign_count = %s WHERE credential_id = %s",
            (verification.new_sign_count, stored_credential["credential_id"]),
        )
        token = issue_session(connection)
    return {"token": token}


@app.get("/api/profile")
def get_profile():
    with db() as connection:
        account = connection.execute(
            "SELECT username FROM admin_account WHERE id = %s", (ADMIN_ACCOUNT_ID,)
        ).fetchone()
        passkeys = connection.execute(
            "SELECT credential_id, name, created_at FROM passkeys ORDER BY created_at"
        ).fetchall()
    return {
        "username": account["username"] if account else "",
        "passkeys": [
            {
                "id": encode_base64url(bytes(passkey["credential_id"])),
                "name": passkey["name"],
                "created_at": passkey["created_at"],
            }
            for passkey in passkeys
        ],
    }


class UsernameChangeInput(BaseModel):
    username: str = Field(min_length=3, max_length=32, pattern=USERNAME_PATTERN)
    current_password: str = Field(min_length=1, max_length=1024)


@app.put(
    "/api/profile/username",
    responses={
        403: {"description": "The current password is incorrect"},
        422: {"description": "The username is not valid"},
    },
)
def change_username(data: UsernameChangeInput):
    with db() as connection:
        account = connection.execute(
            "SELECT password_hash FROM admin_account WHERE id = %s FOR UPDATE",
            (ADMIN_ACCOUNT_ID,),
        ).fetchone()
        if account is None or not verify_password(data.current_password, account["password_hash"]):
            raise HTTPException(403, "Current password is incorrect")
        connection.execute(
            "UPDATE admin_account SET username = %s WHERE id = %s",
            (data.username, ADMIN_ACCOUNT_ID),
        )
    return {"username": data.username}


@app.put(
    "/api/profile/password",
    responses={
        403: {"description": "The current password is incorrect"},
        422: {"description": "The new password is invalid or unchanged"},
    },
)
def change_password(data: PasswordChangeInput):
    with db() as connection:
        account = connection.execute(
            "SELECT password_hash FROM admin_account WHERE id = %s FOR UPDATE",
            (ADMIN_ACCOUNT_ID,),
        ).fetchone()
        if account is None or not verify_password(data.current_password, account["password_hash"]):
            raise HTTPException(403, "Current password is incorrect")
        if hmac.compare_digest(data.current_password, data.new_password):
            raise HTTPException(422, "New password must be different")
        connection.execute(
            "UPDATE admin_account SET password_hash = %s WHERE id = %s",
            (hash_password(data.new_password), ADMIN_ACCOUNT_ID),
        )
        connection.execute("DELETE FROM admin_sessions")
        token = issue_session(connection)
    return {"token": token}


@app.post(
    "/api/profile/passkeys/registration/options",
    responses={
        400: {"description": "Passkeys require the app's HTTPS origin"},
        500: {"description": "The admin account is not initialized"},
    },
)
def passkey_registration_options(request: Request):
    relying_party_id, _ = passkey_context(request)
    with db() as connection:
        account = connection.execute(
            "SELECT user_handle FROM admin_account WHERE id = %s",
            (ADMIN_ACCOUNT_ID,),
        ).fetchone()
    if account is None:
        raise HTTPException(500, "Admin account is not initialized")
    options = generate_registration_options(
        rp_id=relying_party_id,
        rp_name="Let's Renew",
        user_id=bytes(account["user_handle"]),
        user_name="admin",
        user_display_name="LetsRenew admin",
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED,
            user_verification=UserVerificationRequirement.REQUIRED,
        ),
    )
    with db() as connection:
        connection.execute("DELETE FROM passkey_challenges WHERE expires_at <= CURRENT_TIMESTAMP")
        connection.execute(
            """INSERT INTO passkey_challenges (challenge, purpose, expires_at)
            VALUES (%s, 'registration', CURRENT_TIMESTAMP + INTERVAL '5 minutes')""",
            (options.challenge,),
        )
    return json.loads(options_to_json(options))


@app.post(
    "/api/profile/passkeys/registration/verify",
    responses={
        400: {"description": "The passkey challenge or response is invalid"},
        409: {"description": "This passkey is already registered"},
    },
)
def verify_passkey_registration(data: PasskeyRegistrationInput, request: Request):
    relying_party_id, expected_origin = passkey_context(request)
    challenge = passkey_challenge(data.credential, "registration")
    try:
        verification = verify_registration_response(
            credential=data.credential,
            expected_challenge=challenge,
            expected_rp_id=relying_party_id,
            expected_origin=expected_origin,
            require_user_verification=True,
        )
    except (InvalidRegistrationResponse, TypeError, ValueError) as exc:
        raise HTTPException(400, "Passkey registration could not be verified") from exc
    try:
        with db() as connection:
            connection.execute(
                """INSERT INTO passkeys (credential_id, public_key, sign_count, name)
                VALUES (%s, %s, %s, %s)""",
                (
                    verification.credential_id,
                    verification.credential_public_key,
                    verification.sign_count,
                    data.name,
                ),
            )
    except psycopg.errors.UniqueViolation as exc:
        raise HTTPException(409, "This passkey is already registered") from exc
    return {"id": encode_base64url(verification.credential_id), "name": data.name}


@app.delete(
    "/api/profile/passkeys/{credential_id}",
    responses={
        400: {"description": "The passkey identifier is invalid"},
        404: {"description": "The passkey does not exist"},
    },
)
def delete_passkey(credential_id: str):
    decoded_credential_id = decode_base64url(credential_id)
    with db() as connection:
        deleted = connection.execute(
            "DELETE FROM passkeys WHERE credential_id = %s RETURNING credential_id",
            (decoded_credential_id,),
        ).fetchone()
    if deleted is None:
        raise HTTPException(404, "Passkey not found")
    return {"deleted": True}


@app.get("/api/certificates")
def list_certificates():
    with db() as connection:
        rows = connection.execute(
            "SELECT certificates.*, remote_connections.name AS remote_connection_name, "
            "renewal_automations.id AS automation_id, "
            "renewal_automations.enabled AS automation_enabled "
            "FROM certificates LEFT JOIN remote_connections "
            "ON remote_connections.id = certificates.remote_connection_id "
            "LEFT JOIN renewal_automations "
            "ON renewal_automations.certificate_id = certificates.id "
            "ORDER BY certificates.name"
        ).fetchall()
    return [certificate_details(row) for row in rows]


def certificate_inspection(certificate: x509.Certificate) -> dict[str, Any]:
    """The names a certificate covers, a label taken from the first, and its validity."""
    try:
        domains = certificate.extensions.get_extension_for_class(
            x509.SubjectAlternativeName
        ).value.get_values_for_type(x509.DNSName)
    except x509.ExtensionNotFound:
        common_name = certificate.subject.get_attributes_for_oid(x509.oid.NameOID.COMMON_NAME)
        domains = [str(common_name[0].value)] if common_name else []
    domains = list(dict.fromkeys(domain.lower() for domain in domains))
    name = next((domain.removeprefix("*.") for domain in domains), "certificate")
    return {"name": name, "domains": domains, **certificate_summary(certificate)}


BROWSABLE_SUFFIXES = {".pem", ".crt", ".cer", ".key"}
# Only these can hold a certificate to describe in the file browser; a .key never does.
DESCRIBABLE_SUFFIXES = {".pem", ".crt", ".cer"}
# Reading each file is a round trip on a remote machine, so a folder with hundreds of
# certificates is described only as far as these limits reach; the rest show their file name.
BROWSE_DESCRIBE_LIMIT = 40
BROWSE_DESCRIBE_SECONDS = 15


def describe_certificate_file(contents: bytes) -> dict[str, Any] | None:
    """What the file browser shows for a certificate file, or None when it holds none.

    The common name is the certificate's own subject name, which says which site the file is
    for when folders and files are named with ids; a certificate without one falls back to its
    first domain. The first certificate in the file is the one described (a chain starts with the
    certificate itself).
    """
    try:
        certificate = x509.load_pem_x509_certificate(contents)
    except ValueError:
        return None
    inspection = certificate_inspection(certificate)
    names = certificate.subject.get_attributes_for_oid(x509.oid.NameOID.COMMON_NAME)
    common_name = str(names[0].value) if names else ""
    domains = inspection["domains"]
    return {
        "common_name": common_name or (domains[0] if domains else ""),
        "domains": domains,
        "issued_at": inspection["issued_at"],
        "expires_at": inspection["expires_at"],
        "issuer": inspection["issuer"],
    }


def describable_paths(entry: dict[str, Any]) -> list[str]:
    """The files to read to describe a browse entry: its own, or those a folder may hold."""
    if entry["is_directory"]:
        return [posixpath.join(entry["path"], name) for name in CERTIFICATE_FILE_CANDIDATES]
    if remote_suffix(entry["name"]) in DESCRIBABLE_SUFFIXES:
        return [entry["path"]]
    return []


def first_certificate_details(
    paths: list[str], read_file: Callable[[str], bytes | None]
) -> dict[str, Any] | None:
    """Describes the first of the files that holds a certificate. A time-out is passed on."""
    for path in paths:
        try:
            contents = read_file(path)
        except TimeoutError:
            raise
        except OSError:
            continue
        details = describe_certificate_file(contents) if contents else None
        if details:
            return details
    return None


def add_certificate_details(
    entries: list[dict[str, Any]], read_file: Callable[[str], bytes | None]
) -> None:
    """Adds `details` to the certificate files, and to the folders that hold a certificate.

    A folder named with an id (OPNsense's ACME client keeps `certs/67b0e5556d0591.89396230/`)
    is told apart by the certificate inside it, so it is described by its `cert.pem` or
    `fullchain.pem`. Only as many entries as the browse limits allow are read.
    """
    deadline = time.monotonic() + BROWSE_DESCRIBE_SECONDS
    described = 0
    for entry in entries:
        paths = describable_paths(entry)
        if not paths:
            continue
        if described >= BROWSE_DESCRIBE_LIMIT or time.monotonic() > deadline:
            break
        described += 1
        try:
            details = first_certificate_details(paths, read_file)
        except TimeoutError:
            return
        if details:
            entry["details"] = details


def mounted_root(deployment: bool) -> str:
    """The real path of the mounted certificate or deployment directory."""
    try:
        return os.path.realpath(DEPLOY_DIR if deployment else CERTIFICATES_DIR, strict=True)
    except (OSError, RuntimeError) as exc:
        kind = "deployment" if deployment else "certificate"
        raise HTTPException(422, f"The mounted {kind} directory is unavailable") from exc


def requested_directory(root: str, path: str) -> str:
    """The directory to open: the root, or `path` once it is known to stay inside the root."""
    if not path:
        return root
    try:
        relative = PurePath(path).relative_to(PurePath(root))
    except ValueError as exc:
        raise HTTPException(422, "A path is outside the mounted directory") from exc
    if ".." in relative.parts:
        raise HTTPException(422, "A path is outside the mounted directory")
    return str(Path(root, *relative.parts))


def existing_directory(root: str, requested: str) -> str:
    try:
        resolved = os.path.realpath(requested, strict=True)
        if os.path.commonpath((root, resolved)) != root:
            raise HTTPException(422, "A path is outside the mounted certificate directory")
        if not os.path.isdir(resolved):
            raise HTTPException(422, "The selected path is not a directory")
    except (OSError, RuntimeError) as exc:
        raise HTTPException(422, "The selected directory is not readable") from exc
    return resolved


def local_entries(directory: str, directories_only: bool) -> list[dict[str, Any]]:
    """Folders, and certificate or key files unless only folders were asked for, folders first."""
    entries = []
    try:
        for item in Path(directory).iterdir():
            is_directory = item.is_dir()
            if is_directory or (not directories_only and item.suffix.lower() in BROWSABLE_SUFFIXES):
                entries.append({"name": item.name, "path": str(item), "is_directory": is_directory})
    except OSError as exc:
        raise HTTPException(422, "The selected directory is not readable") from exc
    entries.sort(key=lambda entry: (not entry["is_directory"], entry["name"].lower()))
    return entries


def read_local_certificate_file(root: str, file_path: str) -> bytes | None:
    """The start of a file, as long as it really is inside the mounted directory."""
    try:
        resolved = os.path.realpath(file_path, strict=True)
        if os.path.commonpath((root, resolved)) != root or not os.path.isfile(resolved):
            return None
        with open(resolved, "rb") as handle:
            return handle.read(CERTIFICATE_READ_LIMIT)
    except (OSError, RuntimeError):
        return None


def browse_local_directory(
    path: str, directories_only: bool, deployment: bool = False, describe: bool = False
) -> dict[str, Any]:
    root = mounted_root(deployment)
    if not path and not deployment and os.path.isdir(os.path.join(root, "live")):
        # A mounted Certbot tree opens at its certificates.
        path = os.path.join(root, "live")
    resolved = existing_directory(root, requested_directory(root, path))
    parent = str(Path(resolved).parent)
    if os.path.commonpath((root, parent)) != root:
        parent = root
    entries = local_entries(resolved, directories_only)
    if describe:
        add_certificate_details(
            entries, lambda file_path: read_local_certificate_file(root, file_path)
        )
    return {"path": resolved, "parent": parent, "entries": entries}


def list_remote_directory(
    sftp: RemoteFiles, path: str
) -> tuple[str, list[paramiko.SFTPAttributes]]:
    normalized = sftp.normalize(path)
    return normalized, sftp.listdir_attr(normalized)


def open_remote_directory(
    sftp: RemoteFiles, candidates: list[str]
) -> tuple[str, list[paramiko.SFTPAttributes]]:
    """Lists the first of the candidate directories that can be read; the last must be."""
    for candidate in candidates[:-1]:
        try:
            return list_remote_directory(sftp, candidate)
        except TimeoutError:
            raise
        except OSError:
            continue
    try:
        return list_remote_directory(sftp, candidates[-1])
    except TimeoutError:
        raise
    except OSError as exc:
        raise HTTPException(
            422, f"Could not browse {candidates[-1]} on the remote machine"
        ) from exc


def remote_suffix(filename: str) -> str:
    return "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


def remote_entries(
    normalized: str, attributes: list[paramiko.SFTPAttributes], directories_only: bool
) -> list[dict[str, Any]]:
    entries = []
    for attribute in attributes:
        is_directory = stat.S_ISDIR(attribute.st_mode or 0)
        if is_directory or (
            not directories_only and remote_suffix(attribute.filename) in BROWSABLE_SUFFIXES
        ):
            child = f"{normalized.rstrip('/')}/{attribute.filename}"
            entries.append(
                {"name": attribute.filename, "path": child, "is_directory": is_directory}
            )
    entries.sort(key=lambda entry: (not entry["is_directory"], entry["name"].lower()))
    return entries


def read_remote_certificate_file(sftp: RemoteFiles, file_path: str) -> bytes | None:
    with sftp.open(file_path, "rb") as handle:
        return handle.read(CERTIFICATE_READ_LIMIT)


def browse_remote_directory(
    connection_id: int, path: str, directories_only: bool, describe: bool = False
) -> dict[str, Any]:
    if path and not re.fullmatch(REMOTE_PATH_PATTERN, path):
        raise HTTPException(422, "The remote directory path must be absolute")
    # Without a path, start where certificates usually are (a setting), else at the root.
    candidates = [path] if path else [load_settings()["remote_certificate_directory"], "/"]
    with ssh_session(load_trusted_connection(connection_id)) as client, open_sftp(client) as sftp:
        normalized, attributes = open_remote_directory(sftp, candidates)
        entries = remote_entries(normalized, attributes, directories_only)
        if describe:
            add_certificate_details(
                entries, lambda file_path: read_remote_certificate_file(sftp, file_path)
            )
    parent = normalized.rstrip("/").rsplit("/", 1)[0] or "/"
    return {"path": normalized, "parent": parent, "entries": entries}


@app.get(
    "/api/files/browse",
    responses={
        404: {"description": "The remote connection does not exist"},
        409: {"description": "The remote connection's host key is not trusted yet"},
        422: {"description": "The directory is outside the allowed area or unreadable"},
        502: {"description": "The remote machine could not be reached or refused the login"},
    },
)
@app.get("/api/certificates/browse")
def browse_files(
    path: str = "",
    remote_connection_id: int | None = None,
    directories_only: bool = False,
    purpose: Literal["certificate", "deployment"] = "certificate",
    describe: bool = False,
):
    """Lists a folder. With `describe`, certificate files and the folders that hold one carry
    `details` (their common name, names, issuer and dates) so that entries named alike can be
    told apart, in every browse window (also when only folders are listed)."""
    if remote_connection_id is not None:
        return browse_remote_directory(remote_connection_id, path, directories_only, describe)
    return browse_local_directory(path, directories_only, purpose == "deployment", describe)


def automation_query(
    connection: psycopg.Connection[DictRow], automation_id: uuid.UUID
) -> DictRow | None:
    return connection.execute(
        """SELECT renewal_automations.id AS automation_id,
            renewal_automations.certificate_id,
            renewal_automations.enabled AS automation_enabled,
            renewal_automations.created_at AS automation_created_at,
            certificates.*,
            remote_connections.name AS remote_connection_name
        FROM renewal_automations
        JOIN certificates ON certificates.id = renewal_automations.certificate_id
        LEFT JOIN remote_connections
            ON remote_connections.id = certificates.remote_connection_id
        WHERE renewal_automations.id = %s""",
        (automation_id,),
    ).fetchone()


@app.get("/api/automations")
def list_automations():
    with db() as connection:
        rows = connection.execute(
            """SELECT renewal_automations.id AS automation_id,
                renewal_automations.certificate_id,
                renewal_automations.enabled AS automation_enabled,
                renewal_automations.created_at AS automation_created_at,
                certificates.*,
                remote_connections.name AS remote_connection_name
            FROM renewal_automations
            JOIN certificates ON certificates.id = renewal_automations.certificate_id
            LEFT JOIN remote_connections
                ON remote_connections.id = certificates.remote_connection_id
            ORDER BY certificates.name"""
        ).fetchall()
    return [renewal_automation_details(row) for row in rows]


@app.get(
    "/api/automations/{automation_id}",
    responses={404: {"description": RENEWAL_AUTOMATION_NOT_FOUND}},
)
def get_automation(automation_id: uuid.UUID):
    with db() as connection:
        row = automation_query(connection, automation_id)
    if row is None:
        raise HTTPException(404, RENEWAL_AUTOMATION_NOT_FOUND)
    return renewal_automation_details(row)


@app.post(
    "/api/certificates/inspect",
    dependencies=CLOSES_SSH,
    responses={
        404: {"description": "The remote connection does not exist"},
        409: {"description": "The remote connection's host key is not trusted yet"},
        422: {"description": "The certificate is outside the mounted directory or unreadable"},
        502: {"description": "The remote machine could not be reached or refused the login"},
    },
)
def inspect_certificate(data: CertificateSourceInput):
    if data.location == "remote":
        if data.remote_connection_id is None:
            raise HTTPException(422, "Choose the remote connection that holds the certificate")
        certificate = load_remote_certificate(data.remote_connection_id, data.cert_path)
    else:
        cert_path = resolve_certificate_path(data.cert_path)
        try:
            contents = cert_path.read_bytes()
        except OSError as exc:
            raise HTTPException(422, "Certificate path must be a readable file") from exc
        try:
            certificate = x509.load_pem_x509_certificate(contents)
        except ValueError as exc:
            raise HTTPException(422, "File is not a valid PEM certificate") from exc

    return certificate_inspection(certificate)


@app.post(
    "/api/certificates/import",
    dependencies=CLOSES_SSH,
    responses={
        404: {"description": "The remote connection does not exist"},
        409: {"description": "The remote connection's host key is not trusted yet"},
        422: {"description": "A path is outside the mounted directory or unreadable"},
        502: {"description": "The remote machine could not be reached or refused the login"},
    },
)
def import_certificate(data: ImportInput):
    if data.location == "remote":
        return import_remote_certificate(data)
    cert_path = resolve_certificate_path(data.cert_path)
    try:
        certificate_contents = cert_path.read_bytes()
        x509.load_pem_x509_certificate(certificate_contents)
    except OSError as exc:
        raise HTTPException(422, "Certificate path must be a readable file") from exc
    except ValueError as exc:
        raise HTTPException(422, "File is not a valid PEM certificate") from exc
    if data.key_path:
        key_path = resolve_certificate_path(data.key_path)
        try:
            key_path.read_bytes()
        except OSError as exc:
            raise HTTPException(422, "Private key path must be a readable file") from exc
    with db() as connection:
        connection.execute(
            """INSERT INTO certificates
            (name, domains, cert_path, key_path, deploy_path, managed, created_at, location)
            VALUES (%s, '[]', %s, %s, %s, FALSE, %s, 'local')
            ON CONFLICT(name) DO UPDATE SET cert_path=excluded.cert_path,
                key_path=excluded.key_path, deploy_path=excluded.deploy_path, managed=FALSE,
                location='local', remote_connection_id=NULL, remote_deploy_path=NULL,
                remote_info=NULL, pending_issue=FALSE, account_email=NULL,
                source_connection_id=NULL""",
            (
                data.name,
                data.cert_path,
                data.key_path,
                data.deploy_path,
                datetime.now(UTC).isoformat(),
            ),
        )
    log_event(data.name, "info", f"Started tracking the certificate at {data.cert_path}")
    return {"status": "imported"}


def import_remote_certificate(data: ImportInput) -> dict[str, str]:
    if data.remote_connection_id is None:
        raise HTTPException(422, "Choose the remote connection that holds the certificate")
    if not re.fullmatch(REMOTE_PATH_PATTERN, data.cert_path):
        raise HTTPException(422, "The certificate path on the remote machine must be absolute")
    if data.key_path and not re.fullmatch(REMOTE_PATH_PATTERN, data.key_path):
        raise HTTPException(422, "The private key path on the remote machine must be absolute")
    summary = read_remote_certificate(data.remote_connection_id, data.cert_path)
    with db() as connection:
        connection.execute(
            """INSERT INTO certificates
            (name, domains, cert_path, key_path, deploy_path, managed, created_at, location,
             remote_connection_id, remote_info)
            VALUES (%s, '[]', %s, %s, NULL, FALSE, %s, 'remote', %s, %s)
            ON CONFLICT(name) DO UPDATE SET cert_path=excluded.cert_path,
                key_path=excluded.key_path,
                deploy_path=NULL, managed=FALSE, location='remote',
                remote_connection_id=excluded.remote_connection_id,
                remote_deploy_path=NULL, remote_info=excluded.remote_info,
                pending_issue=FALSE, account_email=NULL, source_connection_id=NULL""",
            (
                data.name,
                data.cert_path,
                data.key_path,
                datetime.now(UTC).isoformat(),
                data.remote_connection_id,
                json.dumps(summary),
            ),
        )
    log_event(data.name, "info", f"Started tracking the remote certificate at {data.cert_path}")
    return {"status": "imported"}


CERTIFICATE_FILE_CANDIDATES = (
    "fullchain.pem",
    "cert.pem",
    "certificate.pem",
    "tls.crt",
    "server.crt",
)
KEY_FILE_CANDIDATES = ("privkey.pem", "key.pem", "tls.key", "server.key", "private.key")
MAX_DISCOVERED_DIRECTORIES = 200
# How far below the chosen directory a scan looks.
MAX_SCAN_DEPTH = 3
# A scan answers within this many seconds with what it found, ahead of the proxy's 60 s limit.
SCAN_TIME_LIMIT = 40
SCAN_REQUEST_TIMEOUT = 10
SCAN_WORKERS = 4
# Tracking many certificates answers within this many seconds, ahead of the proxy's 60 s limit.
IMPORT_TIME_LIMIT = 40
# A certificate file is a few kilobytes, even with its chain.
CERTIFICATE_READ_LIMIT = 100_000


class DiscoverInput(BaseModel):
    # Empty starts where certificates usually are: the mounted `live` directory, or the
    # "remote certificate directory" setting on a remote machine.
    path: str = Field(default="", max_length=1024)
    location: Literal["local", "remote"] = "local"
    remote_connection_id: int | None = None


class ImportManyInput(BaseModel):
    certificates: list[ImportInput] = Field(min_length=1, max_length=MAX_DISCOVERED_DIRECTORIES)


def is_letsencrypt_certificate(certificate: x509.Certificate) -> bool:
    """True when Let's Encrypt (or its staging service, "(STAGING) Let's Encrypt") issued it."""
    names = certificate.issuer.get_attributes_for_oid(
        x509.oid.NameOID.ORGANIZATION_NAME
    ) + certificate.issuer.get_attributes_for_oid(x509.oid.NameOID.COMMON_NAME)
    return any("let's encrypt" in str(name.value).lower() for name in names)


def find_certificate_files(
    directory: str,
    files: Mapping[str, int | None],
    read_file: Callable[[str, int | None], bytes | None],
    find_key: Callable[[str], str | None] = lambda _directory: None,
) -> dict[str, Any] | None:
    """Describes the certificate in a directory (and its key), or None when there isn't one.

    `files` maps the names of the files in the directory to their sizes, where known. A key that
    is not beside the certificate is looked for with `find_key`.
    """
    certificate_name = next((name for name in CERTIFICATE_FILE_CANDIDATES if name in files), None)
    if certificate_name is None:
        return None
    cert_path = posixpath.join(directory, certificate_name)
    contents = read_file(cert_path, files[certificate_name])
    if contents is None:
        return None
    try:
        certificate = x509.load_pem_x509_certificate(contents)
    except ValueError:
        return None
    key_name = next((name for name in KEY_FILE_CANDIDATES if name in files), None)
    return {
        **certificate_inspection(certificate),
        "name": posixpath.basename(directory.rstrip("/")) or "certificate",
        "cert_path": cert_path,
        "key_path": posixpath.join(directory, key_name) if key_name else find_key(directory),
        "letsencrypt": is_letsencrypt_certificate(certificate),
    }


def sibling_key_directory(directory: str) -> str | None:
    """Where a key is kept when certificates and keys sit in parallel folders.

    OPNsense's ACME plugin keeps `certs/<id>/fullchain.pem` and `keys/<id>/private.key`, so a
    certificate in a folder below `certs` has its key in the same place below `keys`.
    """
    parts = directory.split("/")
    if "certs" not in parts:
        return None
    index = len(parts) - 1 - parts[::-1].index("certs")
    return "/".join([*parts[:index], "keys", *parts[index + 1 :]])


def readable_names(entries: list[tuple[str, bool, int | None]]) -> set[str]:
    return {name for name, is_directory, _ in entries if not is_directory}


def opaque_name(name: str) -> bool:
    """A folder name that says nothing about the site, such as the hex id of a certificate."""
    return "." not in name


def name_certificates(certificates: list[dict[str, Any]]) -> None:
    """Names a certificate after its folder, or after its first domain when the folder is an id.

    Names must be unique, so a name that is taken gets the folder's name after it.
    """
    taken: set[str] = set()
    for certificate in certificates:
        folder = certificate["name"]
        domain = next((item for item in certificate["domains"] if item), None)
        name = domain.removeprefix("*.") if opaque_name(folder) and domain else folder
        if name in taken:
            name = f"{name}-{folder}"
        taken.add(name)
        certificate["name"] = name


@dataclass
class DirectoryScan:
    """What a scan learned about one directory. `entries` is None when it was not looked at."""

    path: str
    entries: list[tuple[str, bool, int | None]] | None = None
    certificate: dict[str, Any] | None = None


def directory_scanner(
    list_directory: Callable[[str], list[tuple[str, bool, int | None]]],
    read_file: Callable[[str, int | None], bytes | None],
    deadline: float,
    find_key: Callable[[str], str | None],
) -> Callable[[str], DirectoryScan]:
    """Returns a function that looks at one directory, or skips it once the deadline has passed."""

    def look_at(path: str) -> DirectoryScan:
        if time.monotonic() > deadline:
            return DirectoryScan(path)
        try:
            entries = list_directory(path)
            files = {name: size for name, is_directory, size in entries if not is_directory}
            return DirectoryScan(
                path, entries, find_certificate_files(path, files, read_file, find_key)
            )
        except TimeoutError:
            return DirectoryScan(path)
        except OSError:
            return DirectoryScan(path, [])

    return look_at


def sibling_key_finder(
    list_directory: Callable[[str], list[tuple[str, bool, int | None]]],
) -> Callable[[str], str | None]:
    """Returns a function that finds the key kept in a `keys` directory beside a certificate's."""

    def find_key(directory: str) -> str | None:
        keys = sibling_key_directory(directory)
        if keys is None:
            return None
        try:
            names = readable_names(list_directory(keys))
        except OSError:
            return None
        key_name = next((name for name in KEY_FILE_CANDIDATES if name in names), None)
        return posixpath.join(keys, key_name) if key_name else None

    return find_key


def child_directories(scan: DirectoryScan) -> list[str]:
    return [
        posixpath.join(scan.path, name)
        for name, is_directory, _ in sorted(scan.entries or [])
        if is_directory
    ]


def scan_for_certificates(
    root: str,
    list_directory: Callable[[str], list[tuple[str, bool, int | None]]],
    read_file: Callable[[str, int | None], bytes | None],
    workers: int = 1,
) -> dict[str, Any]:
    """Finds the certificates in a directory and in the directories below it.

    Pointing at a Certbot tree (one with a `live` directory) scans `live`, so its certificates
    are found by choosing /etc/letsencrypt as well as /etc/letsencrypt/live. Directories are
    visited level by level, a few at a time, and the scan stops at its time or directory limit
    with what it found so far, saying how many directories it did not get to.
    """
    deadline = time.monotonic() + SCAN_TIME_LIMIT
    if any(name == "live" and is_directory for name, is_directory, _ in list_directory(root)):
        root = posixpath.join(root, "live")
    look_at = directory_scanner(
        list_directory, read_file, deadline, sibling_key_finder(list_directory)
    )

    certificates: list[dict[str, Any]] = []
    unchecked = 0
    checked = 0
    level = [root]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for depth in range(MAX_SCAN_DEPTH + 1):
            room = MAX_DISCOVERED_DIRECTORIES - checked
            unchecked += max(len(level) - room, 0)
            results = list(pool.map(look_at, level[:room]))
            checked += len(results)
            unchecked += sum(result.entries is None for result in results)
            certificates.extend(result.certificate for result in results if result.certificate)
            level = [
                child
                for result in results
                if depth < MAX_SCAN_DEPTH
                for child in child_directories(result)
            ]
    name_certificates(certificates)
    return {
        "path": root,
        "certificates": certificates,
        "unchecked_directories": unchecked,
    }


def discover_local_certificates(path: str) -> dict[str, Any]:
    start = browse_local_directory(path, directories_only=False)["path"]
    root = os.path.realpath(CERTIFICATES_DIR, strict=True)

    def inside_mount(candidate: str) -> str:
        resolved = os.path.realpath(candidate, strict=True)
        if os.path.commonpath((root, resolved)) != root:
            raise OSError("outside the mounted certificate directory")
        return resolved

    def list_directory(directory: str) -> list[tuple[str, bool, int | None]]:
        with os.scandir(inside_mount(directory)) as entries:
            return [(entry.name, entry.is_dir(), None) for entry in entries]

    def read_file(file_path: str, _size: int | None) -> bytes | None:
        try:
            with open(inside_mount(file_path), "rb") as handle:
                return handle.read(CERTIFICATE_READ_LIMIT)
        except OSError:
            return None

    return scan_for_certificates(start, list_directory, read_file)


class RemoteScanner:
    """Reads a remote machine's directories over several SFTP channels of one connection.

    Each worker thread gets a channel of its own, so the reads overlap. A request here is a
    round trip to the machine, and a scan makes many of them.
    """

    def __init__(self, client: paramiko.SSHClient):
        self.client = client
        self._local = threading.local()
        self._lock = threading.Lock()
        self._channels: list[RemoteFiles] = []

    def sftp(self) -> RemoteFiles:
        channel = getattr(self._local, "sftp", None)
        if channel is None:
            channel = open_sftp(self.client, SCAN_REQUEST_TIMEOUT)
            self._local.sftp = channel
            with self._lock:
                self._channels.append(channel)
        return channel

    def list_directory(self, directory: str) -> list[tuple[str, bool, int | None]]:
        return [
            (
                attribute.filename,
                stat.S_ISDIR(attribute.st_mode or 0),
                # A link's size is the length of its target, not of the file it points to.
                None if stat.S_ISLNK(attribute.st_mode or 0) else attribute.st_size,
            )
            for attribute in self.sftp().listdir_attr(directory)
        ]

    def read_file(self, file_path: str, size: int | None) -> bytes | None:
        try:
            with self.sftp().open(file_path, "rb") as handle:
                # Asking for exactly the file's size saves the request that would find its end.
                return handle.read(min(size or CERTIFICATE_READ_LIMIT, CERTIFICATE_READ_LIMIT))
        except TimeoutError:
            raise
        except OSError:
            return None

    def close(self) -> None:
        for channel in self._channels:
            channel.close()


def discover_remote_certificates(connection_id: int, path: str) -> dict[str, Any]:
    if path and not re.fullmatch(REMOTE_PATH_PATTERN, path):
        raise HTTPException(422, "The remote directory path must be absolute")
    candidates = [path] if path else [load_settings()["remote_certificate_directory"], "/"]
    with ssh_session(load_trusted_connection(connection_id)) as client:
        with open_sftp(client) as sftp:
            start, _ = open_remote_directory(sftp, candidates)
        scanner = RemoteScanner(client)
        try:
            return scan_for_certificates(
                start, scanner.list_directory, scanner.read_file, workers=SCAN_WORKERS
            )
        finally:
            scanner.close()


@app.post(
    "/api/certificates/discover",
    responses={
        404: {"description": "The remote connection does not exist"},
        409: {"description": "The remote connection's host key is not trusted yet"},
        422: {"description": "The directory is outside the allowed area or unreadable"},
        502: {"description": "The remote machine could not be reached or refused the login"},
    },
)
def discover_certificates(data: DiscoverInput):
    """Lists the existing certificates found in a directory, ready to be tracked or adopted."""
    if data.location == "remote":
        if data.remote_connection_id is None:
            raise HTTPException(422, "Choose the remote connection that holds the certificates")
        return discover_remote_certificates(data.remote_connection_id, data.path)
    return discover_local_certificates(data.path)


def try_import(item: ImportInput, unreachable: dict[int, str], deadline: float) -> str:
    """Tracks one certificate of a batch. Returns why it could not be, or "" when it was."""
    connection_id = item.remote_connection_id if item.location == "remote" else None
    if connection_id in unreachable:
        return unreachable[connection_id]
    if time.monotonic() > deadline:
        return "Not tracked: this took too long. Select it and track it again"
    try:
        import_certificate(item)
    except HTTPException as exc:
        detail = str(exc.detail)
        if connection_id is not None and exc.status_code == 502:
            unreachable[connection_id] = detail
        return detail
    return ""


@app.post(
    "/api/certificates/import-many",
    dependencies=CLOSES_SSH,
    responses={
        404: {"description": "A remote connection does not exist; reported for that certificate"},
        409: {"description": "A host key is not trusted yet; reported for that certificate"},
        422: {"description": "The request is not a list of certificates to track"},
        502: {
            "description": "A remote machine could not be reached; reported for that certificate"
        },
    },
)
def import_many_certificates(data: ImportManyInput):
    """Starts tracking several existing certificates; each one succeeds or fails on its own.

    It answers within the proxy's time limit: a machine that can't be reached is tried once, and
    what is left when time runs out is reported so it can be tracked again.
    """
    deadline = time.monotonic() + IMPORT_TIME_LIMIT
    unreachable: dict[int, str] = {}
    results = []
    for item in data.certificates:
        detail = try_import(item, unreachable, deadline)
        results.append(
            {"name": item.name, "status": "failed", "detail": detail}
            if detail
            else {"name": item.name, "status": "imported", "detail": ""}
        )
    return {"results": results}


@app.post(
    "/api/certificates/{certificate_id}/check",
    dependencies=CLOSES_SSH,
    responses={
        404: {"description": "The certificate is not tracked"},
        409: {"description": "Only imported remote certificates are read from the other machine"},
        422: {"description": "The certificate file on the remote machine cannot be read"},
        502: {"description": "The remote machine could not be reached"},
    },
)
async def check_certificate(certificate_id: uuid.UUID):
    with db() as connection:
        row = connection.execute(
            "SELECT * FROM certificates WHERE id = %s", (certificate_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(404, CERTIFICATE_NOT_FOUND)
    if not source_is_remote(row, row["source_connection_id"]):
        raise HTTPException(409, "Only imported remote certificates can be checked")
    await asyncio.to_thread(refresh_remote_certificate, row)
    return {"status": "checked"}


@app.delete(
    "/api/certificates/{certificate_id}",
    responses={404: {"description": "The certificate is not tracked"}},
)
def delete_certificate(certificate_id: uuid.UUID):
    with db() as connection:
        row = connection.execute(
            "DELETE FROM certificates WHERE id = %s RETURNING name", (certificate_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(404, CERTIFICATE_NOT_FOUND)
    log_event(row["name"], "info", "Stopped tracking the certificate")
    return {"status": "deleted"}


@app.get("/api/providers/catalog")
def provider_catalog():
    return PROVIDER_CATALOG


def catalog_fields(plugin: str) -> dict[str, dict[str, Any]]:
    return {field["key"]: field for field in catalog_entry(plugin).get("fields", [])}


def provider_summary(provider: DictRow) -> dict[str, Any]:
    """A provider as the settings page sees it: what is saved, but never a secret value.

    The names of the credentials that are set let the edit form say "saved", and only the fields
    that are settings (an endpoint, a region) are sent back so the form can show them.
    """
    config = decrypt_config(provider["config"])
    credentials = {key: value for key, value in config.get("credentials", {}).items() if value}
    settings = {
        key for key, field in catalog_fields(provider["plugin"]).items() if not field["secret"]
    }
    return {
        "id": provider["id"],
        "name": provider["name"],
        "plugin": provider["plugin"],
        "package": provider["package"],
        "enabled": provider["enabled"],
        "has_credentials": bool(credentials),
        "configured_fields": sorted(credentials),
        "values": {key: value for key, value in credentials.items() if key in settings},
        "options": config.get("options", {}),
    }


# A package name as PyPI accepts it, so that nothing else can be handed to pip.
PACKAGE_NAME_PATTERN = r"^[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?$"


@app.get("/api/providers/plugins")
def list_plugins():
    return {"installed": installed_plugins()}


class PluginInstallInput(BaseModel):
    package: str = Field(max_length=100, pattern=PACKAGE_NAME_PATTERN)


@app.post(
    "/api/providers/plugins",
    responses={502: {"description": "The DNS plugin package could not be installed"}},
)
def install_plugin(data: PluginInstallInput):
    """Installs a DNS plugin before a certificate needs it, such as for a provider being added."""
    ensure_plugin(data.package)
    name = normalized_package(data.package)
    return {"package": name, "version": installed_plugins().get(name)}


@app.get("/api/providers")
def list_providers():
    with db() as connection:
        providers = connection.execute(
            "SELECT id, name, plugin, package, config, enabled FROM providers ORDER BY name"
        ).fetchall()
    return [provider_summary(provider) for provider in providers]


class ProviderEnabledInput(BaseModel):
    enabled: bool


@app.put(
    "/api/providers/{provider_id}/enabled",
    responses={404: {"description": "The DNS provider does not exist"}},
)
def set_provider_enabled(provider_id: int, data: ProviderEnabledInput):
    with db() as connection:
        cursor = connection.execute(
            "UPDATE providers SET enabled = %s WHERE id = %s", (data.enabled, provider_id)
        )
    if not cursor.rowcount:
        raise HTTPException(404, PROVIDER_NOT_FOUND)
    return {"status": "updated"}


@app.post("/api/providers")
def save_provider(data: ProviderInput):
    config = cipher.encrypt(
        json.dumps(
            {"credentials": data.credentials, "options": data.options},
            separators=(",", ":"),
        ).encode()
    ).decode()
    with db() as connection:
        [created] = connection.execute(
            "INSERT INTO providers (name, plugin, package, config) VALUES (%s, %s, %s, %s) "
            "RETURNING id",
            (data.name, data.plugin, data.package, config),
        ).fetchall()
    return {"id": created["id"]}


class ProviderUpdateInput(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    # Only what is filled in is replaced; a credential left out or blank keeps its saved value.
    credentials: dict[str, str] = {}
    # Replaces the saved options when given, and keeps them when left out.
    options: dict[str, str] | None = None


def changed_credentials(plugin: str, saved: dict[str, str], sent: dict[str, str]) -> dict[str, str]:
    """The saved credentials with what the form sent.

    A secret is never shown again, so leaving it blank keeps it. A setting such as an endpoint is
    shown, so clearing it removes it, unless the provider can't work without it.
    """
    fields = catalog_fields(plugin)
    credentials = dict(saved)
    for key, value in sent.items():
        field = fields.get(key)
        if value:
            credentials[key] = value
        elif field and not field["secret"]:
            if not field["optional"]:
                raise HTTPException(422, f"{field['label']} is required")
            credentials.pop(key, None)
    return credentials


def credentials_can_be_saved(plugin: str, credentials: dict[str, str]) -> bool:
    """Whether the names (and, for an INI file, the values) can be written the way Certbot reads."""
    if any(not re.fullmatch(r"[a-zA-Z0-9_-]+", key) for key in credentials):
        return False
    if catalog_entry(plugin).get("mode", "ini") != "ini":
        return True
    return not any("\n" in value or "\r" in value for value in credentials.values())


@app.put(
    "/api/providers/{provider_id}",
    responses={
        404: {"description": "The DNS provider does not exist"},
        422: {"description": "A credential name or value cannot be saved, or a setting is missing"},
        500: {"description": "The saved provider credentials could not be decrypted"},
    },
)
def update_provider(provider_id: int, data: ProviderUpdateInput):
    """Renames a provider and replaces the credentials and options that were sent."""
    with db() as connection:
        provider = connection.execute(
            "SELECT plugin, config FROM providers WHERE id = %s FOR UPDATE", (provider_id,)
        ).fetchone()
        if provider is None:
            raise HTTPException(404, PROVIDER_NOT_FOUND)
        config = decrypt_config(provider["config"])
        credentials = changed_credentials(
            provider["plugin"], config.get("credentials", {}), data.credentials
        )
        if not credentials_can_be_saved(provider["plugin"], credentials):
            raise HTTPException(422, "Invalid DNS credential field")
        options = config.get("options", {}) if data.options is None else data.options
        encrypted = cipher.encrypt(
            json.dumps(
                {"credentials": credentials, "options": options}, separators=(",", ":")
            ).encode()
        ).decode()
        connection.execute(
            "UPDATE providers SET name = %s, config = %s WHERE id = %s",
            (data.name, encrypted, provider_id),
        )
    return {"status": "updated"}


@app.delete(
    "/api/providers/{provider_id}",
    responses={
        404: {"description": "The DNS provider does not exist"},
        409: {"description": "Managed certificates still use the DNS provider"},
    },
)
def delete_provider(provider_id: int):
    with db() as connection:
        managed_certificates = connection.execute(
            "SELECT COUNT(*) AS total FROM certificates WHERE provider_id = %s AND managed",
            (provider_id,),
        ).fetchone()
        if managed_certificates and managed_certificates["total"]:
            raise HTTPException(
                409, "DNS provider is used by managed certificates; change those certificates first"
            )
        cursor = connection.execute("DELETE FROM providers WHERE id = %s", (provider_id,))
    if not cursor.rowcount:
        raise HTTPException(404, PROVIDER_NOT_FOUND)
    return {"status": "deleted"}


@app.post(
    "/api/providers/{provider_id}/install",
    responses={
        404: {"description": "The DNS provider does not exist"},
        502: {"description": "The DNS plugin package could not be installed"},
    },
)
def install_provider(provider_id: int):
    with db() as connection:
        provider = connection.execute(
            "SELECT package FROM providers WHERE id = %s", (provider_id,)
        ).fetchone()
    if provider is None:
        raise HTTPException(404, PROVIDER_NOT_FOUND)
    ensure_plugin(provider["package"])
    return {"status": "installed"}


async def resolve_issue_request(data: IssueInput) -> tuple[list[str], str, int | None]:
    """Checks what issuing needs and returns the domains, account email and remote connection."""
    domains = [domain.strip().lower() for domain in data.domains]
    if any(not re.fullmatch(r"\*\.[a-z0-9.-]+|[a-z0-9.-]+", domain) for domain in domains):
        raise HTTPException(422, "One or more domain names are invalid")
    email = data.email or load_settings()["acme_email"]
    if not email:
        raise HTTPException(
            422, "Enter an account email, or save one under Settings > Let's Encrypt"
        )
    remote_connection_id = None
    if data.location == "remote":
        if data.serve_app or data.deploy_path:
            raise HTTPException(422, "A remote certificate is copied to the remote machine only")
        if data.remote_connection_id is None or not data.remote_deploy_path:
            raise HTTPException(422, "Choose a remote connection and a directory on that machine")
        await asyncio.to_thread(load_trusted_connection, data.remote_connection_id)
        remote_connection_id = data.remote_connection_id
    with db() as connection:
        provider = connection.execute(
            "SELECT enabled FROM providers WHERE id = %s", (data.provider_id,)
        ).fetchone()
    if provider is None:
        raise HTTPException(404, PROVIDER_NOT_FOUND)
    if not provider["enabled"]:
        raise HTTPException(409, "DNS provider is disabled; enable it in the settings first")
    return domains, email, remote_connection_id


async def issue_certificate_request(data: IssueInput) -> None:
    domains, email, remote_connection_id = await resolve_issue_request(data)
    deploy_path = str(APP_TLS_DIR) if data.serve_app else data.deploy_path
    await asyncio.to_thread(
        issue_certificate,
        data.name,
        domains,
        email,
        data.provider_id,
        deploy_path,
        remote_connection_id,
        data.remote_deploy_path if remote_connection_id else None,
    )


@app.post(
    "/api/certificates/{certificate_id}/renewal-only",
    dependencies=CLOSES_SSH,
    status_code=201,
    responses={
        404: {"description": "The certificate, DNS provider or remote connection does not exist"},
        409: {
            "description": "The certificate is already renewed by Let's Renew, another one has "
            "the name, the remote host key is untrusted or the DNS provider is disabled"
        },
        422: {"description": "A domain name or the account email is missing or invalid"},
    },
)
async def set_up_renewal_only(certificate_id: uuid.UUID, data: IssueInput):
    """Turns a tracked certificate into one that is renewed, without issuing a new one now.

    The existing files stay in use. When they are inside the renewal window (or "Renew now" is
    chosen), the first certificate is issued and copied to the chosen destination.
    """
    domains, _, remote_connection_id = await resolve_issue_request(data)
    deploy_path = str(APP_TLS_DIR) if data.serve_app else data.deploy_path
    with db() as connection:
        row = connection.execute(
            "SELECT * FROM certificates WHERE id = %s FOR UPDATE", (certificate_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(404, CERTIFICATE_NOT_FOUND)
        if row["managed"]:
            raise HTTPException(409, "Let's Renew already renews this certificate")
        if connection.execute(
            "SELECT 1 FROM certificates WHERE name = %s AND id <> %s",
            (data.name, certificate_id),
        ).fetchone():
            raise HTTPException(409, f"Another certificate is already named {data.name}")
        source_connection_id = row["remote_connection_id"] if row["location"] == "remote" else None
        connection.execute(
            """UPDATE certificates SET name = %s, domains = %s, deploy_path = %s, managed = TRUE,
                provider_id = %s, location = %s, remote_connection_id = %s,
                remote_deploy_path = %s, pending_issue = TRUE, account_email = %s,
                source_connection_id = %s
            WHERE id = %s""",
            (
                data.name,
                json.dumps(domains),
                None if remote_connection_id else deploy_path,
                data.provider_id,
                data.location,
                remote_connection_id,
                data.remote_deploy_path if remote_connection_id else None,
                data.email or None,
                source_connection_id,
                certificate_id,
            ),
        )
        automation = connection.execute(
            """INSERT INTO renewal_automations (certificate_id, enabled, created_at)
            VALUES (%s, TRUE, %s)
            ON CONFLICT (certificate_id) DO UPDATE SET enabled = TRUE
            RETURNING id""",
            (certificate_id, datetime.now(UTC).isoformat()),
        ).fetchone()
    log_event(
        data.name,
        "info",
        "Automatic renewal turned on; a new certificate is issued when the existing one is due",
    )
    return get_automation(cast(DictRow, automation)["id"])


@app.post(
    "/api/certificates/issue",
    dependencies=[*CLOSES_SSH, *TRACKS_PROGRESS],
    status_code=202,
    responses={
        404: {"description": "The chosen DNS provider or remote connection does not exist"},
        409: {"description": "The remote connection's host key is not trusted yet"},
        422: {"description": "A domain name, DNS plugin option or the account email is invalid"},
        500: {"description": "The saved provider credentials could not be decrypted"},
        502: {"description": "The DNS plugin or Certbot failed"},
    },
)
async def issue(data: IssueInput):
    await issue_certificate_request(data)
    return {"status": "issued"}


@app.post(
    "/api/automations",
    dependencies=[*CLOSES_SSH, *TRACKS_PROGRESS],
    status_code=201,
    responses={
        404: {"description": "The chosen DNS provider or remote connection does not exist"},
        409: {"description": "The remote host key is untrusted or the DNS provider is disabled"},
        422: {"description": "A domain name, DNS plugin option or the account email is invalid"},
        500: {
            "description": (
                "Provider credentials could not be decrypted or the automation was not created"
            )
        },
        502: {"description": "The DNS plugin or Certbot failed"},
    },
)
async def create_automation(data: IssueInput):
    await issue_certificate_request(data)
    with db() as connection:
        row = connection.execute(
            """SELECT renewal_automations.id
            FROM renewal_automations
            JOIN certificates ON certificates.id = renewal_automations.certificate_id
            WHERE certificates.name = %s""",
            (data.name,),
        ).fetchone()
    if row is None:
        raise HTTPException(500, "Renewal automation was not created")
    return get_automation(row["id"])


@app.post(
    "/api/certificates/{certificate_id}/automation",
    status_code=201,
    responses={
        404: {"description": MANAGED_CERTIFICATE_NOT_FOUND},
        500: {"description": "Renewal automation could not be enabled"},
    },
)
def setup_certificate_automation(certificate_id: uuid.UUID):
    with db() as connection:
        certificate = connection.execute(
            "SELECT id FROM certificates WHERE id = %s AND managed = TRUE",
            (certificate_id,),
        ).fetchone()
        if certificate is None:
            raise HTTPException(404, MANAGED_CERTIFICATE_NOT_FOUND)
        row = connection.execute(
            """INSERT INTO renewal_automations (certificate_id, enabled, created_at)
            VALUES (%s, TRUE, %s)
            ON CONFLICT (certificate_id) DO UPDATE SET enabled = TRUE
            RETURNING id""",
            (certificate_id, datetime.now(UTC).isoformat()),
        ).fetchone()
    if row is None:
        raise HTTPException(500, "Could not enable renewal automation")
    details = get_automation(row["id"])
    log_event(details["certificate"]["name"], "info", "Automatic renewal turned on")
    return details


@app.put(
    "/api/automations/{automation_id}",
    responses={404: {"description": RENEWAL_AUTOMATION_NOT_FOUND}},
)
def update_automation(automation_id: uuid.UUID, data: AutomationUpdateInput):
    with db() as connection:
        row = connection.execute(
            """UPDATE renewal_automations SET enabled = %s
            WHERE id = %s RETURNING id""",
            (data.enabled, automation_id),
        ).fetchone()
    if row is None:
        raise HTTPException(404, RENEWAL_AUTOMATION_NOT_FOUND)
    details = get_automation(row["id"])
    log_event(
        details["certificate"]["name"],
        "info",
        "Automatic renewal turned on" if data.enabled else "Automatic renewal paused",
    )
    return details


@app.delete(
    "/api/automations/{automation_id}",
    responses={404: {"description": RENEWAL_AUTOMATION_NOT_FOUND}},
)
def delete_automation(automation_id: uuid.UUID):
    with db() as connection:
        row = connection.execute(
            """DELETE FROM renewal_automations WHERE id = %s
            RETURNING (SELECT name FROM certificates WHERE id = certificate_id) AS name""",
            (automation_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(404, RENEWAL_AUTOMATION_NOT_FOUND)
    log_event(row["name"], "info", "Automatic renewal turned off")
    return {"status": "deleted"}


@app.post(
    "/api/certificates/{certificate_id}/renew",
    dependencies=[*CLOSES_SSH, *TRACKS_PROGRESS],
    responses={
        404: {"description": "No managed certificate has this id"},
        409: {"description": "The certificate's DNS provider was removed"},
        422: {
            "description": "A saved provider option is invalid, or a hook directory is outside it"
        },
        500: {"description": "Saved credentials or certificate files are unreadable"},
        502: {"description": "The DNS plugin or Certbot failed"},
    },
)
async def renew(certificate_id: uuid.UUID):
    with db() as connection:
        row = connection.execute(MANAGED_CERTIFICATE_SQL, (certificate_id,)).fetchone()
    if row is None:
        raise HTTPException(404, MANAGED_CERTIFICATE_NOT_FOUND)
    log_event(row["name"], "info", "Renewing now: requested in the app")
    if row["pending_issue"]:
        hooks = await asyncio.to_thread(issue_first_certificate, row)
        return {"status": "renewed", "hooks": hooks}
    try:
        result = await asyncio.to_thread(run_renewal, row, True)
    except HTTPException as exc:
        log_event(row["name"], "error", "Renewal could not start", failure_text(exc))
        raise
    if not record_renewal(row["name"], result):
        raise HTTPException(502, f"Certificate renewal failed: {result.stderr[-3000:]}")
    report_stage("copy", row["name"])
    await asyncio.to_thread(deliver_certificate, row)
    hooks = await asyncio.to_thread(run_deploy_hooks, certificate_id)
    return {"status": "renewed", "hooks": hooks}


class DestinationInput(BaseModel):
    location: Literal["local", "remote"]
    deploy_path: str | None = None
    remote_connection_id: int | None = None
    remote_deploy_path: str | None = Field(
        default=None, max_length=1024, pattern=REMOTE_PATH_PATTERN
    )


@app.put(
    "/api/certificates/{certificate_id}/destination",
    dependencies=CLOSES_SSH,
    responses={
        404: {"description": "No managed certificate has this id"},
        409: {
            "description": "The certificate serves Let's Renew's own HTTPS, or the remote "
            "connection's host key is not trusted yet"
        },
        422: {"description": "A remote copy needs a connection and a directory on that machine"},
        500: {"description": "A certificate file to copy is missing"},
        502: {"description": "The remote machine could not be reached or refused the login"},
    },
)
async def change_destination(certificate_id: uuid.UUID, data: DestinationInput):
    """Saves where a managed certificate is copied, and copies its current files there now.

    A certificate that has not been issued yet has nothing of its own to copy; the destination is
    saved for its first renewal.
    """
    with db() as connection:
        row = connection.execute(MANAGED_CERTIFICATE_SQL, (certificate_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Managed certificate not found")
    if row["deploy_path"] == str(APP_TLS_DIR):
        raise HTTPException(
            409,
            "This certificate serves Let's Renew's own HTTPS, so its copy directory can't change",
        )
    remote = data.location == "remote"
    if remote:
        if data.remote_connection_id is None or not data.remote_deploy_path:
            raise HTTPException(422, "Choose a remote connection and a directory on that machine")
        await asyncio.to_thread(load_trusted_connection, data.remote_connection_id)
    destination = {
        "location": data.location,
        "deploy_path": None if remote else (data.deploy_path or None),
        "remote_connection_id": data.remote_connection_id if remote else None,
        "remote_deploy_path": data.remote_deploy_path if remote else None,
    }
    if not row["pending_issue"]:
        await asyncio.to_thread(deliver_certificate, {**row, **destination})
    with db() as connection:
        connection.execute(
            "UPDATE certificates SET location = %s, deploy_path = %s, remote_connection_id = %s, "
            "remote_deploy_path = %s WHERE id = %s",
            (
                destination["location"],
                destination["deploy_path"],
                destination["remote_connection_id"],
                destination["remote_deploy_path"],
                certificate_id,
            ),
        )
    return {"status": "saved" if row["pending_issue"] else "copied"}


class HookInput(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    kind: Literal["copy", "symlink", "command"]
    # Without a connection a copy or link is made in the mounted deployment directory.
    remote_connection_id: int | None = None
    directory: str | None = Field(default=None, max_length=1024, pattern=REMOTE_PATH_PATTERN)
    # Where the links point: a path as seen by whatever reads them.
    link_target_directory: str | None = Field(
        default=None, max_length=1024, pattern=REMOTE_PATH_PATTERN
    )
    command: str | None = Field(default=None, max_length=1024, pattern=r"^[^\x00\r\n]+$")
    all_files: bool = False
    enabled: bool = True

    @model_validator(mode="after")
    def check_kind(self) -> "HookInput":
        if self.kind == "command":
            if self.remote_connection_id is None or not self.command:
                raise ValueError("A command hook needs a remote connection and a command")
            self.directory = self.link_target_directory = None
            return self
        self.command = None
        if not self.directory:
            raise ValueError("Choose the directory that receives the files")
        if self.kind == "copy":
            self.link_target_directory = None
        elif not self.link_target_directory:
            raise ValueError("Choose the directory that the links point to")
        elif self.link_target_directory.rstrip("/") == self.directory.rstrip("/"):
            raise ValueError("The links can't point into their own directory")
        return self


HOOK_SELECT = """SELECT deploy_hooks.*, remote_connections.name AS remote_connection_name
    FROM deploy_hooks
    LEFT JOIN remote_connections ON remote_connections.id = deploy_hooks.remote_connection_id"""
# A hook as one certificate uses it: with that certificate and how the hook last went there.
CERTIFICATE_HOOK_SELECT = """SELECT deploy_hooks.*,
        remote_connections.name AS remote_connection_name, hook_assignments.certificate_id,
        hook_assignments.last_run_at, hook_assignments.last_status,
        hook_assignments.last_detail,
        (SELECT COUNT(*) - 1 FROM hook_assignments AS users
            WHERE users.hook_id = deploy_hooks.id) AS other_certificates
    FROM hook_assignments
    JOIN deploy_hooks ON deploy_hooks.id = hook_assignments.hook_id
    LEFT JOIN remote_connections ON remote_connections.id = deploy_hooks.remote_connection_id"""
MAX_HOOKS_PER_CERTIFICATE = 20


def with_certificates(
    connection: psycopg.Connection[DictRow], hooks: list[DictRow]
) -> list[dict[str, Any]]:
    """Adds the certificates that use each hook, by name."""
    users = connection.execute(
        """SELECT hook_assignments.hook_id, certificates.id, certificates.name
        FROM hook_assignments JOIN certificates ON certificates.id = hook_assignments.certificate_id
        ORDER BY certificates.name"""
    ).fetchall()
    by_hook: dict[int, list[dict[str, Any]]] = {}
    for user in users:
        by_hook.setdefault(user["hook_id"], []).append({"id": user["id"], "name": user["name"]})
    return [{**hook, "certificates": by_hook.get(hook["id"], [])} for hook in hooks]


def get_hook(hook_id: int) -> dict[str, Any]:
    with db() as connection:
        rows = connection.execute(
            f"{HOOK_SELECT} WHERE deploy_hooks.id = %s", (hook_id,)
        ).fetchall()
        if not rows:
            raise HTTPException(404, HOOK_NOT_FOUND)
        return with_certificates(connection, rows)[0]


def check_hook_target(data: HookInput) -> None:
    """Refuses a hook that could never run: an unusable connection, directory or command."""
    if data.remote_connection_id is not None:
        load_trusted_connection(data.remote_connection_id)
    if data.directory and data.remote_connection_id is None:
        resolve_deploy_directory(data.directory)
    if data.kind == "command" and not load_settings()["allow_remote_commands"]:
        raise HTTPException(409, COMMANDS_OFF)


def insert_hook(connection: psycopg.Connection[DictRow], data: HookInput) -> int:
    [row] = connection.execute(
        """INSERT INTO deploy_hooks
        (name, kind, remote_connection_id, directory, link_target_directory,
         command, all_files, enabled, created_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (
            data.name,
            data.kind,
            data.remote_connection_id,
            data.directory,
            data.link_target_directory,
            data.command,
            data.all_files,
            data.enabled,
            datetime.now(UTC).isoformat(),
        ),
    ).fetchall()
    return row["id"]


def check_hook_capacity(
    connection: psycopg.Connection[DictRow], certificate_id: uuid.UUID, hook_id: int | None
) -> None:
    """Refuses a hook for a certificate that already has the most it may (one it has is fine)."""
    count = connection.execute(
        "SELECT COUNT(*) AS total, COALESCE(BOOL_OR(hook_id = %s), FALSE) AS has_it "
        "FROM hook_assignments WHERE certificate_id = %s",
        (hook_id, certificate_id),
    ).fetchone()
    if count and not count["has_it"] and count["total"] >= MAX_HOOKS_PER_CERTIFICATE:
        raise HTTPException(409, "A certificate can have at most 20 hooks")


def assign_hook(
    connection: psycopg.Connection[DictRow], hook_id: int, certificate_id: uuid.UUID
) -> None:
    check_hook_capacity(connection, certificate_id, hook_id)
    connection.execute(
        "INSERT INTO hook_assignments (hook_id, certificate_id) VALUES (%s, %s) "
        "ON CONFLICT DO NOTHING",
        (hook_id, certificate_id),
    )


def require_managed_certificates(
    connection: psycopg.Connection[DictRow], certificate_ids: list[uuid.UUID]
) -> None:
    found = connection.execute(
        "SELECT COUNT(*) AS total FROM certificates WHERE managed AND id = ANY(%s)",
        (certificate_ids,),
    ).fetchone()
    if found is None or found["total"] != len(certificate_ids):
        raise HTTPException(404, MANAGED_CERTIFICATE_NOT_FOUND)


class HookCreateInput(HookInput):
    # The certificates that use the new hook, which can be changed later.
    certificate_ids: list[uuid.UUID] = Field(default_factory=list, max_length=500)


class HookCertificatesInput(BaseModel):
    certificate_ids: list[uuid.UUID] = Field(max_length=500)


@app.get("/api/hooks")
def list_all_hooks():
    """Every hook, with the certificates that use it."""
    with db() as connection:
        hooks = connection.execute(
            f"{HOOK_SELECT} ORDER BY lower(deploy_hooks.name), deploy_hooks.id"
        ).fetchall()
        return with_certificates(connection, hooks)


@app.post(
    "/api/hooks",
    status_code=201,
    responses={
        404: {"description": "A certificate or remote connection does not exist"},
        409: {
            "description": "Too many hooks on a certificate, the host key is not trusted yet, "
            "or remote commands are switched off"
        },
        422: {"description": "The hook is incomplete, or its directory is outside the mount"},
    },
)
def create_hook_for_many(data: HookCreateInput):
    """Adds a hook that can be used by any number of managed certificates."""
    certificate_ids = list(dict.fromkeys(data.certificate_ids))
    check_hook_target(data)
    with db() as connection:
        require_managed_certificates(connection, certificate_ids)
        for certificate_id in certificate_ids:
            check_hook_capacity(connection, certificate_id, None)
        hook_id = insert_hook(connection, data)
        for certificate_id in certificate_ids:
            assign_hook(connection, hook_id, certificate_id)
    return get_hook(hook_id)


@app.get(
    "/api/certificates/{certificate_id}/hooks",
    responses={404: {"description": MANAGED_CERTIFICATE_NOT_FOUND}},
)
def list_hooks(certificate_id: uuid.UUID):
    """The hooks a managed certificate uses, in the order they run."""
    with db() as connection:
        found = connection.execute(MANAGED_CERTIFICATE_SQL, (certificate_id,)).fetchone()
        if found is None:
            raise HTTPException(404, MANAGED_CERTIFICATE_NOT_FOUND)
        return connection.execute(
            f"{CERTIFICATE_HOOK_SELECT} WHERE hook_assignments.certificate_id = %s "
            "ORDER BY deploy_hooks.id",
            (certificate_id,),
        ).fetchall()


@app.post(
    "/api/certificates/{certificate_id}/hooks",
    status_code=201,
    responses={
        404: {"description": "The certificate or remote connection does not exist"},
        409: {
            "description": "Too many hooks, the host key is not trusted yet, "
            "or remote commands are switched off"
        },
        422: {"description": "The hook is incomplete, or its directory is outside the mount"},
    },
)
def create_hook(certificate_id: uuid.UUID, data: HookInput):
    """Adds a hook for a managed certificate; it can be used by other certificates later."""
    with db() as connection:
        found = connection.execute(MANAGED_CERTIFICATE_SQL, (certificate_id,)).fetchone()
    if found is None:
        raise HTTPException(404, MANAGED_CERTIFICATE_NOT_FOUND)
    check_hook_target(data)
    with db() as connection:
        check_hook_capacity(connection, certificate_id, None)
        hook_id = insert_hook(connection, data)
        assign_hook(connection, hook_id, certificate_id)
    return get_certificate_hook(certificate_id, hook_id)


def get_certificate_hook(certificate_id: uuid.UUID, hook_id: int) -> DictRow:
    with db() as connection:
        row = connection.execute(
            f"{CERTIFICATE_HOOK_SELECT} WHERE hook_assignments.certificate_id = %s "
            "AND hook_assignments.hook_id = %s",
            (certificate_id, hook_id),
        ).fetchone()
    if row is None:
        raise HTTPException(404, HOOK_NOT_FOUND)
    return row


@app.put(
    "/api/certificates/{certificate_id}/hooks/{hook_id}",
    responses={
        404: {"description": "The certificate or the hook does not exist"},
        409: {"description": "The certificate already has the most hooks it may"},
    },
)
def use_hook(certificate_id: uuid.UUID, hook_id: int):
    """Makes a managed certificate use an existing hook (it does nothing if it already does)."""
    get_hook(hook_id)
    with db() as connection:
        require_managed_certificates(connection, [certificate_id])
        assign_hook(connection, hook_id, certificate_id)
    return get_certificate_hook(certificate_id, hook_id)


@app.delete(
    "/api/certificates/{certificate_id}/hooks/{hook_id}",
    responses={404: {"description": "The certificate does not use the hook"}},
)
def stop_using_hook(certificate_id: uuid.UUID, hook_id: int):
    """Stops a certificate using a hook. The hook itself stays for the certificates that use it."""
    with db() as connection:
        row = connection.execute(
            "DELETE FROM hook_assignments WHERE certificate_id = %s AND hook_id = %s "
            "RETURNING hook_id",
            (certificate_id, hook_id),
        ).fetchone()
    if row is None:
        raise HTTPException(404, HOOK_NOT_FOUND)
    return {"status": "removed"}


@app.put(
    "/api/hooks/{hook_id}",
    responses={
        404: {"description": "The hook or remote connection does not exist"},
        409: {
            "description": "The host key is not trusted yet, or remote commands are switched off"
        },
        422: {"description": "The hook is incomplete, or its directory is outside the mount"},
    },
)
def update_hook(hook_id: int, data: HookInput):
    """Changes a hook for every certificate that uses it."""
    check_hook_target(data)
    with db() as connection:
        row = connection.execute(
            """UPDATE deploy_hooks SET name = %s, kind = %s, remote_connection_id = %s,
                directory = %s, link_target_directory = %s, command = %s, all_files = %s,
                enabled = %s
            WHERE id = %s RETURNING id""",
            (
                data.name,
                data.kind,
                data.remote_connection_id,
                data.directory,
                data.link_target_directory,
                data.command,
                data.all_files,
                data.enabled,
                hook_id,
            ),
        ).fetchone()
    if row is None:
        raise HTTPException(404, HOOK_NOT_FOUND)
    return get_hook(hook_id)


@app.put(
    "/api/hooks/{hook_id}/certificates",
    responses={
        404: {"description": "The hook or a certificate does not exist"},
        409: {"description": "A certificate already has the most hooks it may"},
    },
)
def set_hook_certificates(hook_id: int, data: HookCertificatesInput):
    """Chooses exactly which managed certificates use a hook."""
    get_hook(hook_id)
    wanted = list(dict.fromkeys(data.certificate_ids))
    with db() as connection:
        require_managed_certificates(connection, wanted)
        connection.execute(
            "DELETE FROM hook_assignments WHERE hook_id = %s AND NOT (certificate_id = ANY(%s))",
            (hook_id, wanted),
        )
        for certificate_id in wanted:
            assign_hook(connection, hook_id, certificate_id)
    return get_hook(hook_id)


@app.delete("/api/hooks/{hook_id}", responses={404: {"description": HOOK_NOT_FOUND}})
def delete_hook(hook_id: int):
    """Deletes a hook, which stops it running for every certificate that used it."""
    with db() as connection:
        row = connection.execute(
            "DELETE FROM deploy_hooks WHERE id = %s RETURNING id", (hook_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(404, HOOK_NOT_FOUND)
    return {"status": "deleted"}


@app.post(
    "/api/certificates/{certificate_id}/hooks/{hook_id}/run",
    dependencies=CLOSES_SSH,
    responses={
        404: {"description": "The certificate does not use the hook"},
        409: {
            "description": "The host key is not trusted yet, or remote commands are switched off"
        },
        422: {"description": "A directory is outside the mounted deployment directory"},
        500: {"description": "A certificate file is missing"},
        502: {"description": "The remote machine could not be reached, or its command failed"},
    },
)
def run_hook(certificate_id: uuid.UUID, hook_id: int):
    """Runs one hook for one certificate now, whether or not it is enabled, and says how it went."""
    get_certificate_hook(certificate_id, hook_id)
    with db() as connection:
        waiting = connection.execute(
            "SELECT 1 FROM certificates WHERE id = %s AND pending_issue", (certificate_id,)
        ).fetchone()
    if waiting:
        raise HTTPException(
            409,
            "Let's Renew has not issued this certificate yet. The hook runs after the first issue",
        )
    results = run_deploy_hooks(certificate_id, hook_id)
    if not results:
        raise HTTPException(404, MANAGED_CERTIFICATE_NOT_FOUND)
    return results[0]


class RenewManyInput(BaseModel):
    certificate_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)
    provider_id: int


@app.post(
    "/api/certificates/renew-many",
    dependencies=[*CLOSES_SSH, *TRACKS_PROGRESS],
    responses={
        404: {"description": "The DNS provider does not exist"},
        409: {"description": "The DNS provider is disabled"},
        422: {"description": "No account email is saved in the settings"},
        500: {
            "description": "A certificate file to copy is missing; reported for that certificate"
        },
        502: {"description": "Certbot or a remote machine failed; reported for that certificate"},
    },
)
async def renew_many(data: RenewManyInput):
    """Renews several managed certificates one after another, each verified by the chosen provider.

    Each certificate is reported on its own, so one failure doesn't stop the others.
    """
    with db() as connection:
        provider = connection.execute(
            "SELECT enabled FROM providers WHERE id = %s", (data.provider_id,)
        ).fetchone()
    if provider is None:
        raise HTTPException(404, PROVIDER_NOT_FOUND)
    if not provider["enabled"]:
        raise HTTPException(409, "DNS provider is disabled; enable it in the settings first")
    email = load_settings()["acme_email"]
    if not email:
        raise HTTPException(422, "Save the account email in the settings first")
    results = []
    for completed, certificate_id in enumerate(data.certificate_ids):
        report_completed(completed)
        with db() as connection:
            row = connection.execute(MANAGED_CERTIFICATE_SQL, (certificate_id,)).fetchone()
        if row is None:
            results.append(
                {"id": certificate_id, "status": "failed", "detail": "Not a managed certificate"}
            )
            continue
        try:
            await asyncio.to_thread(
                issue_certificate,
                row["name"],
                json.loads(row["domains"]),
                email,
                data.provider_id,
                row["deploy_path"],
                row["remote_connection_id"] if row["location"] == "remote" else None,
                row["remote_deploy_path"] if row["location"] == "remote" else None,
            )
        except HTTPException as exc:
            detail = str(exc.detail)
        except Exception as exc:
            # The raw error can carry command output or paths, so it goes to the server log only.
            print(f"Renewal failed for {row['name']}: {exc}", flush=True)
            detail = "Renewal failed. See the server log for details."
        else:
            results.append(
                {"id": certificate_id, "name": row["name"], "status": "renewed", "detail": ""}
            )
            continue
        results.append(
            {"id": certificate_id, "name": row["name"], "status": "failed", "detail": detail}
        )
    return {"results": results}


class SettingsInput(BaseModel):
    acme_email: str = Field(default="", max_length=254, pattern=r"^([^@\s]+@[^@\s]+\.[^@\s]+)?$")
    acme_staging: bool = False
    renew_before_days: int = Field(default=RENEW_BEFORE_DAYS, ge=1, le=89)
    remote_certificate_directory: str = Field(
        default="/etc/letsencrypt/live", max_length=1024, pattern=REMOTE_PATH_PATTERN
    )
    allow_remote_commands: bool = False
    hook_timeout_seconds: int = Field(default=30, ge=5, le=300)


def log_entry(row: DictRow, detail: str | None) -> dict[str, Any]:
    return {
        "id": row["id"],
        "certificate": row["certificate_name"],
        "level": row["level"],
        "message": row["message"],
        "detail": detail,
        "created_at": row["created_at"].isoformat(),
    }


def log_preview(detail: str | None) -> str | None:
    """The end of a log's output, for the list; the log's own page has all of it."""
    if detail is None or len(detail) <= LOG_PREVIEW_LIMIT:
        return detail
    return f"…{detail[-LOG_PREVIEW_LIMIT:]}"


@app.get(
    "/api/logs",
    responses={422: {"description": "The level, limit or position is not valid"}},
)
def list_logs(
    certificate: str | None = Query(default=None, max_length=100),
    level: Literal["info", "warning", "error"] | None = None,
    limit: int = Query(default=LOG_PAGE_SIZE, ge=1, le=MAX_LOG_PAGE_SIZE),
    before: int | None = Query(default=None, ge=1, le=MAX_ROW_ID),
):
    """Events for one certificate or all of them, newest first. Pass the last id as `before`."""
    with db() as connection:
        rows = connection.execute(
            """SELECT id, certificate_name, level, message, detail, created_at
            FROM certificate_logs
            WHERE (%(certificate)s::text IS NULL OR certificate_name = %(certificate)s)
                AND (%(level)s::text IS NULL OR level = %(level)s)
                AND (%(before)s::bigint IS NULL OR id < %(before)s)
            ORDER BY id DESC LIMIT %(limit)s""",
            {
                "certificate": certificate,
                "level": level,
                "before": before,
                "limit": limit + 1,
            },
        ).fetchall()
    return {
        "logs": [log_entry(row, log_preview(row["detail"])) for row in rows[:limit]],
        "has_more": len(rows) > limit,
    }


@app.get(
    "/api/logs/{log_id}",
    responses={
        404: {"description": "No log has this id"},
        422: {"description": "The id is not a number a log can have"},
    },
)
def get_log(log_id: Annotated[int, PathParameter(ge=1, le=MAX_ROW_ID)]):
    """One event with everything that was kept of its output."""
    with db() as connection:
        row = connection.execute(
            "SELECT id, certificate_name, level, message, detail, created_at "
            "FROM certificate_logs WHERE id = %s",
            (log_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(404, "Log entry not found")
    return log_entry(row, row["detail"])


@app.get(
    "/api/progress/{job_id}",
    responses={404: {"description": "No request with this id is being followed"}},
)
def get_progress(job_id: str):
    """What a request sent with the `X-Progress-Id` header is doing right now."""
    with PROGRESS_LOCK:
        job = progress_jobs.get(job_id)
        if job is None:
            raise HTTPException(404, "Nothing is known about this request")
        return {
            "certificate": job.certificate,
            "stage": job.stage,
            "completed": job.completed,
            "lines": list(job.lines),
        }


@app.get("/api/settings")
def get_settings():
    return load_settings()


@app.put("/api/settings")
def save_settings(data: SettingsInput):
    with db() as connection:
        for key, value in data.model_dump().items():
            connection.execute(
                "INSERT INTO settings (key, value) VALUES (%s, %s) "
                "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                (key, json.dumps(value)),
            )
    return load_settings()


REMOTE_HOST_PATTERN = r"^[A-Za-z0-9]([A-Za-z0-9.:-]*[A-Za-z0-9])?$"


class RemoteConnectionInput(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    host: str = Field(min_length=1, max_length=253, pattern=REMOTE_HOST_PATTERN)
    port: int = Field(default=22, ge=1, le=65535)
    username: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._-]+$")
    auth_method: Literal["password", "key"] = "key"
    # Secrets are encrypted before they are stored and are never returned. Leaving one empty when
    # updating keeps the saved value.
    password: str = ""
    private_key: str = ""
    passphrase: str = ""
    # A key file in the mounted key folder, as an alternative to pasting the key.
    key_path: str | None = Field(default=None, max_length=1024, pattern=r"^/[^\x00]*$")


def remote_connection_summary(row: DictRow) -> dict[str, Any]:
    secrets = decrypt_config(row["secrets"])
    trusted = stored_host_key(row)
    return {
        "host_key_type": trusted.get_name() if trusted else None,
        "host_key_fingerprint": host_key_fingerprint(trusted) if trusted else None,
        "id": row["id"],
        "name": row["name"],
        "host": row["host"],
        "port": row["port"],
        "username": row["username"],
        "auth_method": row["auth_method"],
        "key_path": row["key_path"],
        "has_password": bool(secrets.get("password")),
        "has_private_key": bool(secrets.get("private_key")),
        "has_passphrase": bool(secrets.get("passphrase")),
    }


def remote_secrets(data: RemoteConnectionInput, saved: dict[str, Any]) -> dict[str, str]:
    submitted = {
        "password": data.password,
        "private_key": data.private_key,
        "passphrase": data.passphrase,
    }
    # The credentials of the other method are dropped, so a switch doesn't leave a password behind.
    wanted = ("password",) if data.auth_method == "password" else ("private_key", "passphrase")
    return {name: submitted[name] or saved.get(name, "") for name in wanted}


def check_key_file(path: str, passphrase: str) -> None:
    """Refuses a key file that can't be used now, so the mistake shows up when it is saved."""
    try:
        parse_private_key(resolve_key_file(path).read_text(), passphrase or None)
    except paramiko.PasswordRequiredException as exc:
        raise HTTPException(422, "This key file is protected by a passphrase. Enter it") from exc
    except (paramiko.SSHException, OSError, ValueError) as exc:
        raise HTTPException(
            422, "The file could not be read as a private key. Check the file and the passphrase"
        ) from exc


def check_remote_connection(data: RemoteConnectionInput, secrets: dict[str, str]) -> None:
    if data.auth_method == "password" and not secrets["password"]:
        raise HTTPException(422, "A password is required for password authentication")
    if data.auth_method != "key":
        return
    if not (secrets["private_key"] or data.key_path):
        raise HTTPException(422, "Paste a private key or choose a key file")
    if data.key_path and not secrets["private_key"]:
        check_key_file(data.key_path, secrets["passphrase"])


@app.get("/api/ssh-keys")
def list_key_files():
    """The private keys in the mounted key folder, to pick from when saving a connection."""
    files = find_key_files()
    return {
        "directory": str(SSH_KEYS_DIR),
        "files": files,
        # The keys that need a passphrase, so the form can ask for it.
        "encrypted": [file for file in files if key_is_encrypted(Path(file))],
    }


@app.get("/api/remote-connections")
def list_remote_connections():
    with db() as connection:
        rows = connection.execute("SELECT * FROM remote_connections ORDER BY name").fetchall()
    return [remote_connection_summary(row) for row in rows]


@app.post(
    "/api/remote-connections",
    responses={
        409: {"description": "A remote connection with this name already exists"},
        422: {"description": "The authentication details are incomplete"},
    },
)
def create_remote_connection(data: RemoteConnectionInput):
    secrets = remote_secrets(data, {})
    check_remote_connection(data, secrets)
    encrypted = cipher.encrypt(json.dumps(secrets).encode()).decode()
    try:
        with db() as connection:
            [created] = connection.execute(
                "INSERT INTO remote_connections "
                "(name, host, port, username, auth_method, key_path, secrets, created_at) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (
                    data.name,
                    data.host,
                    data.port,
                    data.username,
                    data.auth_method,
                    data.key_path,
                    encrypted,
                    datetime.now(UTC).isoformat(),
                ),
            ).fetchall()
    except psycopg.errors.UniqueViolation as exc:
        raise HTTPException(409, "A remote connection with this name already exists") from exc
    return {"id": created["id"]}


@app.put(
    "/api/remote-connections/{connection_id}",
    responses={
        404: {"description": "The remote connection does not exist"},
        409: {"description": "A remote connection with this name already exists"},
        422: {"description": "The authentication details are incomplete"},
    },
)
def update_remote_connection(connection_id: int, data: RemoteConnectionInput):
    with db() as connection:
        row = connection.execute(
            "SELECT secrets, host, port FROM remote_connections WHERE id = %s", (connection_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(404, REMOTE_NOT_FOUND)
    secrets = remote_secrets(data, decrypt_config(row["secrets"]))
    check_remote_connection(data, secrets)
    encrypted = cipher.encrypt(json.dumps(secrets).encode()).decode()
    try:
        with db() as connection:
            connection.execute(
                "UPDATE remote_connections SET name = %s, host = %s, port = %s, username = %s, "
                "auth_method = %s, key_path = %s, secrets = %s, "
                "host_key = CASE WHEN host = %s AND port = %s THEN host_key END WHERE id = %s",
                (
                    data.name,
                    data.host,
                    data.port,
                    data.username,
                    data.auth_method,
                    data.key_path,
                    encrypted,
                    data.host,
                    data.port,
                    connection_id,
                ),
            )
    except psycopg.errors.UniqueViolation as exc:
        raise HTTPException(409, "A remote connection with this name already exists") from exc
    ssh_connections.release(connection_id)
    return {"status": "updated"}


@app.delete(
    "/api/remote-connections/{connection_id}",
    responses={
        404: {"description": "The remote connection does not exist"},
        409: {"description": "Certificates still use the remote connection"},
    },
)
def delete_remote_connection(connection_id: int):
    with db() as connection:
        in_use = connection.execute(
            "SELECT (SELECT COUNT(*) FROM certificates WHERE remote_connection_id = %(id)s "
            "OR source_connection_id = %(id)s) "
            "+ (SELECT COUNT(*) FROM deploy_hooks WHERE remote_connection_id = %(id)s) AS total",
            {"id": connection_id},
        ).fetchone()
        if in_use and in_use["total"]:
            raise HTTPException(
                409,
                "Certificates or hooks still use this remote connection; remove or change them "
                "first",
            )
        cursor = connection.execute(
            "DELETE FROM remote_connections WHERE id = %s", (connection_id,)
        )
    if not cursor.rowcount:
        raise HTTPException(404, REMOTE_NOT_FOUND)
    ssh_connections.release(connection_id)
    return {"status": "deleted"}


class TrustInput(BaseModel):
    # The fingerprint the person confirmed, taken from an earlier answer of the same endpoint.
    trust_fingerprint: str | None = Field(default=None, max_length=100)


def test_summary(file_access: str, login_seconds: float) -> str:
    """What a good connection test tells the person, including what is slow or different."""
    if file_access == "sftp":
        text = f"Connected: the login ({login_seconds} s) and SFTP both work."
    else:
        text = (
            f"Connected, the login took {login_seconds} s. This machine has no working SFTP, so "
            "files are browsed, read and copied with ordinary commands instead, which works the "
            "same for certificates."
        )
    if login_seconds > SLOW_LOGIN_SECONDS:
        text += (
            " The login is slow; a machine that looks up the name of each client (OpenSSH's "
            "UseDNS) does that. Turning it off there makes browsing quicker."
        )
    return f"{text} The host key is trusted."


@app.post(
    "/api/remote-connections/{connection_id}/test",
    responses={
        404: {"description": "The remote connection does not exist"},
        409: {"description": "The host key is not trusted yet"},
        422: {"description": "The connection's key file is outside the mounted key folder"},
        502: {"description": "The remote machine could not be reached or refused the login"},
    },
)
def try_remote_connection(connection_id: int, data: TrustInput):
    """Logs in over SSH and opens SFTP. A host seen for the first time must be trusted first.

    The first call returns the host key's fingerprint without logging in; the person compares it
    with the machine's own and calls again with `trust_fingerprint`, which pins the key. Every
    later connection is refused if the machine presents a different key.
    """
    row = load_remote_connection(connection_id)
    if not row["host_key"]:
        key = fetch_host_key(row["host"], row["port"])
        fingerprint = host_key_fingerprint(key)
        if data.trust_fingerprint != fingerprint:
            return {
                "status": "untrusted_host_key",
                "key_type": key.get_name(),
                "fingerprint": fingerprint,
            }
        with db() as connection:
            connection.execute(
                "UPDATE remote_connections SET host_key = %s WHERE id = %s",
                (f"{key.get_name()} {key.get_base64()}", connection_id),
            )
        row = load_remote_connection(connection_id)
    started = time.monotonic()
    with ssh_session(row, reuse=False) as client:
        login_seconds = round(time.monotonic() - started, 1)
        with open_sftp(client) as files:
            files.normalize(".")
            file_access = "commands" if isinstance(files, ShellFiles) else "sftp"
    return {
        "status": "ok",
        "file_access": file_access,
        "login_seconds": login_seconds,
        "message": test_summary(file_access, login_seconds),
    }


@app.delete(
    "/api/remote-connections/{connection_id}/host-key",
    responses={404: {"description": "The remote connection does not exist"}},
)
def forget_host_key(connection_id: int):
    """Un-trusts the pinned host key, for a machine whose key legitimately changed."""
    with db() as connection:
        cursor = connection.execute(
            "UPDATE remote_connections SET host_key = NULL WHERE id = %s", (connection_id,)
        )
    if not cursor.rowcount:
        raise HTTPException(404, REMOTE_NOT_FOUND)
    ssh_connections.release(connection_id)
    return {"status": "forgotten"}


@app.delete("/api/remote-connections/{connection_id}/session")
def close_remote_session(connection_id: int):
    """Closes the open connection to a machine, which the web app does when browsing ends.

    A request that is still using it finishes first. Closing a machine that has no open
    connection, or no longer exists, does nothing.
    """
    ssh_connections.release(connection_id)
    return {"status": "closed"}


@app.get("/api/health")
def health():
    return {"status": "ok", "version": APP_VERSION}


def _database_status() -> tuple[str, str | None, str]:
    try:
        with db() as connection:
            version_row = connection.execute("SHOW server_version").fetchone()
    except psycopg.Error:
        return "down", None, "Unable to connect to the database."
    if version_row is None:
        return "down", None, "Unable to read the database version."
    return "operational", version_row["server_version"], "Database connection is healthy."


def _nginx_status() -> tuple[str, str | None, str]:
    try:
        nginx_pid = int(Path("/run/nginx/nginx.pid").read_text())
        os.kill(nginx_pid, 0)
    except PermissionError:
        nginx_status = "operational"
    except (OSError, ValueError):
        nginx_status = "down"
    else:
        nginx_status = "operational"

    nginx_version = None
    try:
        nginx_result = subprocess.run(
            ["nginx", "-v"], capture_output=True, text=True, timeout=5, check=False
        )
        nginx_output = nginx_result.stderr or nginx_result.stdout
        version_match = re.search(r"nginx version:\s*(.+)", nginx_output)
        if nginx_result.returncode == 0 and version_match:
            nginx_version = version_match.group(1).strip()
    except (OSError, subprocess.TimeoutExpired):
        # nginx health comes from the PID check even when its version command is unavailable.
        nginx_version = None

    detail = (
        "The web server process is running."
        if nginx_status == "operational"
        else "The web server process is unavailable."
    )
    return nginx_status, nginx_version, detail


def _certbot_status() -> tuple[str, str | None, str]:
    try:
        version = importlib.metadata.version("certbot")
    except importlib.metadata.PackageNotFoundError:
        return "unavailable", None, "Certbot is not installed."
    return "operational", version, "Certificate issuer package."


STARTED_AT = datetime.now(UTC)
STATUS_SLUGS = {
    "LetsRenew": "letsrenew",
    "API": "api",
    "PostgreSQL": "postgresql",
    "nginx": "nginx",
    "Python": "python",
    "Certbot": "certbot",
}
STATUS_ABOUT = {
    "letsrenew": (
        "The Let's Renew application: the web app you are using, the API behind it and the "
        "scheduler that checks every six hours which certificates are due for renewal."
    ),
    "api": (
        "The authenticated API that the web app talks to. It issues and renews certificates, "
        "copies them to their destinations and runs the hooks that follow."
    ),
    "postgresql": (
        "The database that stores certificates, renewal automations, hooks, DNS providers "
        "(with their credentials encrypted), remote connections, settings and logs."
    ),
    "nginx": (
        "The web server in front of Let's Renew. It serves the web app over HTTPS and passes API "
        "requests on, and it reloads by itself when the certificate it serves is renewed."
    ),
    "python": "The runtime that the API and the renewal scheduler run in.",
    "certbot": (
        "The ACME client that talks to Let's Encrypt. Let's Renew runs it with the DNS plugin of "
        "the provider that verifies each certificate."
    ),
}
DATABASE_COUNTS = (
    ("Certificates", "certificates"),
    ("Renewal automations", "renewal_automations"),
    ("Deployment hooks", "deploy_hooks"),
    ("DNS providers", "providers"),
    ("Remote connections", "remote_connections"),
    ("Log events", "certificate_logs"),
)
STATUS_NOT_FOUND = "Status component not found"
UNAVAILABLE = "Unavailable"


def fact(label: str, value: object) -> dict[str, str | None]:
    return {"label": label, "value": None if value is None else str(value)}


def duration_text(seconds: float) -> str:
    """The two largest units of a duration, such as "3 days, 4 hours"."""
    remaining = int(seconds)
    parts = []
    for unit, size in (("day", 86400), ("hour", 3600), ("minute", 60)):
        count, remaining = divmod(remaining, size)
        if count:
            parts.append(f"{count} {unit}{'' if count == 1 else 's'}")
    return ", ".join(parts[:2]) or "Less than a minute"


def package_facts(names: tuple[str, ...]) -> list[dict[str, str | None]]:
    facts = []
    for name in names:
        try:
            version = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            version = None
        facts.append(fact(name, version))
    return facts


def letsrenew_facts() -> list[dict[str, str | None]]:
    now = datetime.now(UTC)
    facts = [
        fact("Running since", STARTED_AT.strftime("%Y-%m-%d %H:%M UTC")),
        fact("Uptime", duration_text((now - STARTED_AT).total_seconds())),
        fact("Data directory", DATA_DIR),
        fact("Renewal checks", "Every 6 hours"),
    ]
    try:
        with db() as connection:
            [counts] = connection.execute(
                "SELECT count(*) AS tracked, count(*) FILTER (WHERE managed) AS managed, "
                "(SELECT count(*) FROM renewal_automations WHERE enabled) AS automations "
                "FROM certificates"
            ).fetchall()
        renew_before = load_settings()["renew_before_days"]
    except psycopg.Error:
        return [*facts, fact("Certificates", UNAVAILABLE)]
    return [
        *facts,
        fact("Tracked certificates", counts["tracked"]),
        fact("Managed certificates", counts["managed"]),
        fact("Active renewal automations", counts["automations"]),
        fact("Renews when", f"{renew_before} days or fewer are left"),
    ]


def api_facts() -> list[dict[str, str | None]]:
    return [
        fact("Authentication", "Session token after a password or passkey sign-in"),
        *package_facts(
            ("fastapi", "starlette", "uvicorn", "pydantic", "psycopg", "paramiko", "cryptography")
        ),
    ]


def postgresql_facts() -> list[dict[str, str | None]]:
    counts: list[DictRow | None] = []
    try:
        with db() as connection:
            row = connection.execute(
                "SELECT current_database() AS name, "
                "pg_size_pretty(pg_database_size(current_database())) AS size, "
                "(SELECT count(*) FROM pg_stat_activity "
                "WHERE datname = current_database()) AS connections, "
                "pg_postmaster_start_time() AS started"
            ).fetchone()
            counts = [
                connection.execute(
                    sql.SQL("SELECT count(*) AS total FROM {}").format(sql.Identifier(table))
                ).fetchone()
                for _label, table in DATABASE_COUNTS
            ]
    except psycopg.Error:
        row = None
    if row is None:
        return [fact("Database", UNAVAILABLE)]
    return [
        fact("Database", row["name"]),
        fact("Size", row["size"]),
        fact("Open connections", row["connections"]),
        fact("Server running since", row["started"].astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")),
        *[
            fact(f"{label} stored", count["total"] if count else None)
            for (label, _table), count in zip(DATABASE_COUNTS, counts, strict=True)
        ],
    ]


def served_certificate_text() -> str:
    """What nginx serves for Let's Renew's own address: the issued certificate, or a stand-in."""
    try:
        summary = certificate_summary(
            x509.load_pem_x509_certificate((APP_TLS_DIR / CERTIFICATE_FILENAME).read_bytes())
        )
    except (OSError, ValueError):
        return "A self-signed certificate, until one is issued for this address"
    return f"Issued by {summary['issuer']}, expires {summary['expires_at'][:10]}"


def nginx_facts() -> list[dict[str, str | None]]:
    try:
        pid = Path("/run/nginx/nginx.pid").read_text().strip()
    except OSError:
        pid = None
    return [
        fact("Process ID", pid),
        fact("Server name", os.environ.get("LETSRENEW_SERVER_NAME")),
        fact("HTTPS certificate", served_certificate_text()),
        fact("Certificate directory", APP_TLS_DIR),
    ]


def python_facts() -> list[dict[str, str | None]]:
    return [
        fact("Implementation", platform.python_implementation()),
        fact("Compiler", platform.python_compiler()),
        fact("System", platform.platform()),
        fact("Executable", sys.executable),
        fact("Installed packages", sum(1 for _ in importlib.metadata.distributions())),
    ]


def certbot_facts() -> list[dict[str, str | None]]:
    plugins = sorted(
        f"{dist.metadata['Name']} {dist.version}"
        for dist in importlib.metadata.distributions()
        if dist.metadata["Name"].lower().startswith("certbot-")
    )
    try:
        staging = load_settings()["acme_staging"]
    except psycopg.Error:
        environment = UNAVAILABLE
    else:
        environment = "Staging (untrusted test certificates)" if staging else "Production"
    return [
        fact("Let's Encrypt", environment),
        fact("State directory", LE_DIR),
        fact("DNS plugins", ", ".join(plugins) or "None installed yet"),
    ]


STATUS_FACTS: dict[str, Callable[[], list[dict[str, str | None]]]] = {
    "letsrenew": letsrenew_facts,
    "api": api_facts,
    "postgresql": postgresql_facts,
    "nginx": nginx_facts,
    "python": python_facts,
    "certbot": certbot_facts,
}


def status_components() -> list[dict[str, Any]]:
    database_status, database_version, database_detail = _database_status()
    nginx_status, nginx_version, nginx_detail = _nginx_status()
    certbot_status, certbot_version, certbot_detail = _certbot_status()
    components = [
        {
            "name": "LetsRenew",
            "status": "operational",
            "version": APP_VERSION,
            "detail": "The application is responding.",
        },
        {
            "name": "API",
            "status": "operational",
            "version": importlib.metadata.version("fastapi"),
            "detail": "The authenticated API is responding.",
        },
        {
            "name": "PostgreSQL",
            "status": database_status,
            "version": database_version,
            "detail": database_detail,
        },
        {
            "name": "nginx",
            "status": nginx_status,
            "version": nginx_version,
            "detail": nginx_detail,
        },
        {
            "name": "Python",
            "status": "operational",
            "version": platform.python_version(),
            "detail": "Application runtime.",
        },
        {
            "name": "Certbot",
            "status": certbot_status,
            "version": certbot_version,
            "detail": certbot_detail,
        },
    ]
    return [{**component, "slug": STATUS_SLUGS[component["name"]]} for component in components]


@app.get("/api/status")
def status():
    components = status_components()
    overall_status = (
        "operational"
        if all(component["status"] == "operational" for component in components)
        else "degraded"
    )
    return {
        "overall_status": overall_status,
        "checked_at": datetime.now(UTC).isoformat(),
        "components": components,
    }


@app.get("/api/status/{slug}", responses={404: {"description": "No such component"}})
def status_component(slug: str):
    """One component's health, what it does and the facts that explain it."""
    if slug not in STATUS_FACTS:
        raise HTTPException(404, STATUS_NOT_FOUND)
    component = next(item for item in status_components() if item["slug"] == slug)
    return {
        **component,
        "about": STATUS_ABOUT[slug],
        "checked_at": datetime.now(UTC).isoformat(),
        "facts": STATUS_FACTS[slug](),
    }


STATIC_DIR = Path(__file__).with_name("static")


def mount_static_files(target_app: FastAPI, static_dir: Path = STATIC_DIR) -> None:
    if static_dir.is_dir():
        target_app.mount("/", StaticFiles(directory=static_dir, html=True), name="static")


mount_static_files(app)
