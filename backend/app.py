import asyncio
import hmac
import importlib.metadata
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
from collections.abc import Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import psycopg
from cryptography import x509
from cryptography.fernet import Fernet, InvalidToken
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from psycopg.rows import DictRow, dict_row
from pydantic import BaseModel, Field

DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
LEGACY_SQLITE_PATH = DATA_DIR / "letsrenew.sqlite3"
# PostgreSQL is reached over a UNIX socket by default (the single image's database listens on
# nothing else); LETSRENEW_DATABASE_URL points tests and development at another server.
DATABASE_URL = os.environ.get(
    "LETSRENEW_DATABASE_URL", "host=/run/postgresql dbname=letsrenew user=letsrenew"
)
APP_TLS_DIR = Path(os.environ.get("LETSRENEW_TLS_DIR", "/data/tls/active"))
LE_DIR = DATA_DIR / "letsencrypt"
APP_VERSION = "1.0.2"
PROVIDER_NOT_FOUND = "DNS provider not found"
PRIVATE_KEY_FILENAME = "privkey.pem"
CERTIFICATES_DIR = Path(os.environ.get("CERTIFICATES_DIR", "/certificates"))
CREDENTIALS_DIR = Path(tempfile.gettempdir()) / "letsrenew-credentials"
PASSWORD = os.environ.get("APP_PASSWORD", "")
KEY = os.environ.get("APP_ENCRYPTION_KEY", "")
RENEW_BEFORE_DAYS = int(os.environ.get("RENEW_BEFORE_DAYS", "30"))


API_TOKEN = "API token"
API_KEY = "API key"


def _field(key: str, label: str, secret: bool = True, optional: bool = False) -> dict[str, Any]:
    return {"key": key, "label": label, "secret": secret, "optional": optional}


# The DNS providers that Let's Renew can set up with a form. `fields` are what the settings page
# asks for. Most Certbot plugins read an INI credentials file; Amazon Route 53 reads the
# standard AWS environment variables instead ("env"), and Google Cloud DNS reads a service
# account JSON file ("json"). Anything else can still be added with a custom plugin and raw
# credentials.
PROVIDER_CATALOG: list[dict[str, Any]] = [
    {
        "name": "IONOS",
        "plugin": "ionos",
        "package": "certbot-dns-ionos",
        "fields": [
            _field("dns_ionos_prefix", "API key prefix", secret=False),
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
            _field("aws_access_key_id", "Access key ID", secret=False),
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
            _field("dns_dnsmadeeasy_api_key", API_KEY, secret=False),
            _field("dns_dnsmadeeasy_secret_key", "Secret key"),
        ],
    },
    {
        "name": "Gehirn",
        "plugin": "gehirn",
        "package": "certbot-dns-gehirn",
        "fields": [
            _field("dns_gehirn_api_token", API_TOKEN, secret=False),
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
            _field("dns_ovh_application_key", "Application key", secret=False),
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
            _field("dns_sakuracloud_api_token", API_TOKEN, secret=False),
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


def initialize() -> Fernet:
    if not PASSWORD:
        raise RuntimeError("APP_PASSWORD must be set")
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
                id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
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
        import_legacy_sqlite(connection)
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
            (id, name, domains, cert_path, key_path, deploy_path, managed, provider_id, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (
                certificate["id"],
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
    connection.execute(
        "SELECT setval(pg_get_serial_sequence('certificates', 'id'), "
        "COALESCE((SELECT MAX(id) FROM certificates), 0) + 1, false)"
    )
    LEGACY_SQLITE_PATH.rename(LEGACY_SQLITE_PATH.with_suffix(".sqlite3.migrated"))


cipher = initialize()


def decrypt_config(value: str) -> dict[str, Any]:
    try:
        return json.loads(cipher.decrypt(value.encode()).decode())
    except (InvalidToken, ValueError) as exc:
        raise HTTPException(500, "Could not decrypt saved provider credentials") from exc


DEFAULT_SETTINGS: dict[str, Any] = {
    "acme_email": "",
    "acme_staging": False,
    "renew_before_days": RENEW_BEFORE_DAYS,
}


def load_settings() -> dict[str, Any]:
    with db() as connection:
        rows = connection.execute("SELECT key, value FROM settings").fetchall()
    stored = {row["key"]: json.loads(row["value"]) for row in rows}
    return {key: stored.get(key, default) for key, default in DEFAULT_SETTINGS.items()}


def catalog_entry(plugin: str) -> dict[str, Any]:
    return next((item for item in PROVIDER_CATALOG if item["plugin"] == plugin), {})


def certificate_details(row: DictRow) -> dict[str, Any]:
    result = dict(row)
    cert_path = Path(result["cert_path"])
    try:
        cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
        expiry = cert.not_valid_after_utc
        days_left = (expiry - datetime.now(UTC)).total_seconds() / 86400
        result.update(
            expires_at=expiry.isoformat(),
            days_left=max(0, int(days_left)),
            expired=days_left <= 0,
            available=cert_path.is_file(),
        )
    except (OSError, ValueError):
        result.update(expires_at=None, days_left=None, expired=None, available=False)
    result["managed"] = bool(result["managed"])
    result["serves_app"] = result["deploy_path"] == str(APP_TLS_DIR)
    result["domains"] = json.loads(result["domains"])
    return result


def ensure_plugin(package: str) -> None:
    with PLUGIN_INSTALL_LOCK:
        try:
            importlib.metadata.distribution(package)
            return
        except importlib.metadata.PackageNotFoundError:
            pass
        result = subprocess.run(
            [sys.executable, "-m", "pip", "install", "--user", "--no-input", package],
            capture_output=True,
            text=True,
            timeout=600,
        )
        if result.returncode:
            raise HTTPException(502, f"Could not install DNS plugin: {result.stderr[-2000:]}")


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
    return write_credentials(provider_id, credentials), {}


def issue_certificate(
    name: str,
    domains: list[str],
    email: str,
    provider_id: int,
    deploy_path: str | None,
) -> None:
    with db() as connection:
        provider = connection.execute(
            "SELECT * FROM providers WHERE id = %s", (provider_id,)
        ).fetchone()
    if provider is None:
        raise HTTPException(404, PROVIDER_NOT_FOUND)
    config = decrypt_config(provider["config"])
    plugin = provider["plugin"]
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

    with CERTBOT_LOCK:
        credential_file, environment = prepare_credentials(provider_id, plugin, credentials)
        if credential_file is not None:
            command.extend([f"--dns-{plugin}-credentials", str(credential_file)])
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=1800,
                env={**os.environ, **environment},
            )
        finally:
            if credential_file is not None:
                credential_file.unlink(missing_ok=True)
    if result.returncode:
        raise HTTPException(502, f"Certificate issuance failed: {result.stderr[-3000:]}")

    cert_path = LE_DIR / "live" / name / "fullchain.pem"
    key_path = LE_DIR / "live" / name / PRIVATE_KEY_FILENAME
    deploy_certificate(cert_path, key_path, deploy_path)
    with db() as connection:
        connection.execute(
            """INSERT INTO certificates
            (name, domains, cert_path, key_path, deploy_path, managed, provider_id, created_at)
            VALUES (%s, %s, %s, %s, %s, TRUE, %s, %s)
            ON CONFLICT(name) DO UPDATE SET domains=excluded.domains,
                cert_path=excluded.cert_path, key_path=excluded.key_path,
                deploy_path=excluded.deploy_path, managed=TRUE, provider_id=excluded.provider_id""",
            (
                name,
                json.dumps(domains),
                str(cert_path),
                str(key_path),
                deploy_path,
                provider_id,
                datetime.now(UTC).isoformat(),
            ),
        )


def deploy_certificate(cert_path: Path, key_path: Path, destination: str | None) -> None:
    if not destination:
        return
    target_dir = Path(destination)
    target_dir.mkdir(parents=True, exist_ok=True)
    for source, filename in ((cert_path, "fullchain.pem"), (key_path, PRIVATE_KEY_FILENAME)):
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
        temporary_path.chmod(0o600 if filename == PRIVATE_KEY_FILENAME else 0o644)
        temporary_path.replace(target_file)


def run_renewal(row: DictRow, force: bool = False) -> subprocess.CompletedProcess[str]:
    certificate = dict(row)
    with db() as connection:
        provider = connection.execute(
            "SELECT * FROM providers WHERE id = %s", (certificate["provider_id"],)
        ).fetchone()
    if provider is None:
        raise HTTPException(409, f"DNS provider for {certificate['name']} is missing")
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
        command.append("--force-renewal")
    with CERTBOT_LOCK:
        credential_file, environment = prepare_credentials(
            provider["id"], provider["plugin"], config.get("credentials", {})
        )
        try:
            return subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=1800,
                env={**os.environ, **environment},
            )
        finally:
            if credential_file is not None:
                credential_file.unlink(missing_ok=True)


def renew_due_certificates() -> None:
    with db() as connection:
        rows = connection.execute("SELECT * FROM certificates WHERE managed").fetchall()
    renew_before_days = load_settings()["renew_before_days"]
    for row in rows:
        details = certificate_details(row)
        if details["days_left"] is None or details["days_left"] > renew_before_days:
            continue
        try:
            result = run_renewal(row)
            if result.returncode:
                print(f"Renewal failed for {row['name']}: {result.stderr[-1000:]}", flush=True)
                continue
            deploy_certificate(Path(row["cert_path"]), Path(row["key_path"]), row["deploy_path"])
        except Exception as exc:
            print(f"Renewal failed for {row['name']}: {exc}", flush=True)


async def renewal_loop() -> None:
    while True:
        try:
            await asyncio.to_thread(renew_due_certificates)
        except Exception as exc:
            print(f"Renewal check failed: {exc}", flush=True)
        await asyncio.sleep(6 * 60 * 60)


@asynccontextmanager
async def lifespan(_: FastAPI):
    task = asyncio.create_task(renewal_loop())
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


app = FastAPI(title="LetsRenew", version=APP_VERSION, lifespan=lifespan)


@app.middleware("http")
async def authenticate(request: Request, call_next):
    if request.url.path == "/api/login" or not request.url.path.startswith("/api/"):
        return await call_next(request)
    authorization = request.headers.get("authorization", "")
    supplied = authorization.removeprefix("Bearer ")
    if not hmac.compare_digest(supplied, PASSWORD):
        return unauthorized()
    return await call_next(request)


def unauthorized() -> JSONResponse:
    return JSONResponse({"detail": "Authentication required"}, status_code=401)


class LoginInput(BaseModel):
    password: str


class ProviderInput(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    plugin: str = Field(pattern=r"^[a-z0-9-]+$")
    package: str = Field(pattern=r"^[A-Za-z0-9_.-]+$")
    credentials: dict[str, str] = {}
    options: dict[str, str] = {}


class ImportInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    cert_path: str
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


@app.post("/api/login", responses={401: {"description": "The password is incorrect"}})
def login(data: LoginInput):
    if not hmac.compare_digest(data.password, PASSWORD):
        raise HTTPException(401, "Incorrect password")
    return {"token": PASSWORD}


@app.get("/api/certificates")
def list_certificates():
    with db() as connection:
        rows = connection.execute("SELECT * FROM certificates ORDER BY name").fetchall()
    return [certificate_details(row) for row in rows]


@app.post(
    "/api/certificates/import",
    responses={422: {"description": "A path is outside the mounted directory or unreadable"}},
)
def import_certificate(data: ImportInput):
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
            (name, domains, cert_path, key_path, deploy_path, managed, created_at)
            VALUES (%s, '[]', %s, %s, %s, FALSE, %s)
            ON CONFLICT(name) DO UPDATE SET cert_path=excluded.cert_path,
                key_path=excluded.key_path, deploy_path=excluded.deploy_path, managed=FALSE""",
            (
                data.name,
                data.cert_path,
                data.key_path,
                data.deploy_path,
                datetime.now(UTC).isoformat(),
            ),
        )
    return {"status": "imported"}


@app.delete(
    "/api/certificates/{certificate_id}",
    responses={404: {"description": "The certificate is not tracked"}},
)
def delete_certificate(certificate_id: int):
    with db() as connection:
        cursor = connection.execute("DELETE FROM certificates WHERE id = %s", (certificate_id,))
    if not cursor.rowcount:
        raise HTTPException(404, "Certificate not found")
    return {"status": "deleted"}


@app.get("/api/providers/catalog")
def provider_catalog():
    return PROVIDER_CATALOG


@app.get("/api/providers")
def list_providers():
    with db() as connection:
        providers = connection.execute(
            "SELECT id, name, plugin, package, config FROM providers ORDER BY name"
        ).fetchall()
    return [
        {
            "id": provider["id"],
            "name": provider["name"],
            "plugin": provider["plugin"],
            "package": provider["package"],
            "has_credentials": bool(decrypt_config(provider["config"]).get("credentials")),
        }
        for provider in providers
    ]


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


@app.post(
    "/api/certificates/issue",
    status_code=202,
    responses={
        404: {"description": "The chosen DNS provider does not exist"},
        422: {"description": "A domain name, DNS plugin option or the account email is invalid"},
        500: {"description": "The saved provider credentials could not be decrypted"},
        502: {"description": "The DNS plugin or Certbot failed"},
    },
)
async def issue(data: IssueInput):
    domains = [domain.strip().lower() for domain in data.domains]
    if any(not re.fullmatch(r"\*\.[a-z0-9.-]+|[a-z0-9.-]+", domain) for domain in domains):
        raise HTTPException(422, "One or more domain names are invalid")
    email = data.email or load_settings()["acme_email"]
    if not email:
        raise HTTPException(
            422, "Enter an account email, or save one under Settings > Let's Encrypt"
        )
    deploy_path = str(APP_TLS_DIR) if data.serve_app else data.deploy_path
    await asyncio.to_thread(
        issue_certificate, data.name, domains, email, data.provider_id, deploy_path
    )
    return {"status": "issued"}


@app.post(
    "/api/certificates/{certificate_id}/renew",
    responses={
        404: {"description": "No managed certificate has this id"},
        409: {"description": "The certificate's DNS provider was removed"},
        500: {"description": "Saved credentials or certificate files are unreadable"},
        502: {"description": "The DNS plugin or Certbot failed"},
    },
)
async def renew(certificate_id: int):
    with db() as connection:
        row = connection.execute(
            "SELECT * FROM certificates WHERE id = %s AND managed", (certificate_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(404, "Managed certificate not found")
    result = await asyncio.to_thread(run_renewal, row, True)
    if result.returncode:
        raise HTTPException(502, f"Certificate renewal failed: {result.stderr[-3000:]}")
    await asyncio.to_thread(
        deploy_certificate, Path(row["cert_path"]), Path(row["key_path"]), row["deploy_path"]
    )
    return {"status": "renewed"}


class SettingsInput(BaseModel):
    acme_email: str = Field(default="", max_length=254, pattern=r"^([^@\s]+@[^@\s]+\.[^@\s]+)?$")
    acme_staging: bool = False
    renew_before_days: int = Field(default=RENEW_BEFORE_DAYS, ge=1, le=89)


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
REMOTE_NOT_FOUND = "Remote connection not found"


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
    # A key file on the machine running Let's Renew, as an alternative to pasting the key.
    key_path: str | None = Field(default=None, max_length=1024, pattern=r"^/[^\x00]*$")


def remote_connection_summary(row: DictRow) -> dict[str, Any]:
    secrets = decrypt_config(row["secrets"])
    return {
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


def check_remote_connection(data: RemoteConnectionInput, secrets: dict[str, str]) -> None:
    if data.auth_method == "password" and not secrets["password"]:
        raise HTTPException(422, "A password is required for password authentication")
    if data.auth_method == "key" and not (secrets["private_key"] or data.key_path):
        raise HTTPException(422, "Paste a private key or give the path of a key file")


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
            "SELECT secrets FROM remote_connections WHERE id = %s", (connection_id,)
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
                "auth_method = %s, key_path = %s, secrets = %s WHERE id = %s",
                (
                    data.name,
                    data.host,
                    data.port,
                    data.username,
                    data.auth_method,
                    data.key_path,
                    encrypted,
                    connection_id,
                ),
            )
    except psycopg.errors.UniqueViolation as exc:
        raise HTTPException(409, "A remote connection with this name already exists") from exc
    return {"status": "updated"}


@app.delete(
    "/api/remote-connections/{connection_id}",
    responses={404: {"description": "The remote connection does not exist"}},
)
def delete_remote_connection(connection_id: int):
    with db() as connection:
        cursor = connection.execute(
            "DELETE FROM remote_connections WHERE id = %s", (connection_id,)
        )
    if not cursor.rowcount:
        raise HTTPException(404, REMOTE_NOT_FOUND)
    return {"status": "deleted"}


@app.get("/api/health")
def health():
    return {"status": "ok", "version": APP_VERSION}


STATIC_DIR = Path(__file__).with_name("static")


def mount_static_files(target_app: FastAPI, static_dir: Path = STATIC_DIR) -> None:
    if static_dir.is_dir():
        target_app.mount("/", StaticFiles(directory=static_dir, html=True), name="static")


mount_static_files(app)
