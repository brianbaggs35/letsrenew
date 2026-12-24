import asyncio
import io
import json
import os
import sqlite3
import stat
import subprocess
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock

import app as application
import paramiko
import pytest
from app import db
from cryptography import x509
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

MISSING_ID = "00000000-0000-4000-8000-000000000000"


def auth():
    with db() as connection:
        token = application.issue_session(connection)
    return {"Authorization": f"Bearer {token}"}


def test_login_needs_the_right_username_and_password_and_does_not_say_which_is_wrong(client):
    messages = set()
    for username, password in (
        ("admin", "wrong"),
        ("someone-else", "test-admin-password"),
        ("someone-else", "wrong"),
    ):
        outcome = client.post("/api/login", json={"username": username, "password": password})
        assert outcome.status_code == 401
        messages.add(outcome.json()["detail"])
    assert messages == {"Incorrect username or password"}
    assert client.post("/api/login", json={"password": "test-admin-password"}).status_code == 422
    shouting = client.post(
        "/api/login", json={"username": "ADMIN", "password": "test-admin-password"}
    )
    assert shouting.status_code == 200


def test_login_without_an_account_is_refused(client):
    with db() as connection:
        row = connection.execute("SELECT * FROM admin_account WHERE id = 1").fetchone()
        connection.execute("DELETE FROM admin_account")
    try:
        outcome = client.post(
            "/api/login", json={"username": "admin", "password": "test-admin-password"}
        )
        assert outcome.status_code == 401
    finally:
        with db() as connection:
            connection.execute(
                "INSERT INTO admin_account (id, password_hash, user_handle, username, "
                "setup_completed) VALUES (%s, %s, %s, %s, %s)",
                (
                    row["id"],
                    row["password_hash"],
                    row["user_handle"],
                    row["username"],
                    row["setup_completed"],
                ),
            )


def test_login_rejects_bad_password_and_accepts_good_one(client):
    outcome = client.post("/api/login", json={"username": "admin", "password": "wrong"})
    assert outcome.status_code == 401
    response = client.post(
        "/api/login", json={"username": "admin", "password": "test-admin-password"}
    )
    assert response.status_code == 200
    assert response.json()["token"] != "test-admin-password"
    assert (
        client.get(
            "/api/certificates",
            headers={"Authorization": f"Bearer {response.json()['token']}"},
        ).status_code
        == 200
    )
    with db() as connection:
        password_hash = connection.execute(
            "SELECT password_hash FROM admin_account WHERE id = 1"
        ).fetchone()["password_hash"]
    assert "test-admin-password" not in password_hash
    assert application.verify_password("test-admin-password", password_hash)


def test_api_requires_authentication(client):
    outcome = client.get("/api/certificates")
    assert outcome.status_code == 401
    outcome = client.get("/api/certificates", headers=auth())
    assert outcome.status_code == 200
    assert (
        client.get(
            "/api/certificates",
            headers={"Authorization": "Bearer test-admin-password"},
        ).status_code
        == 401
    )


def test_provider_credentials_are_encrypted_in_database(client):
    response = client.post(
        "/api/providers",
        headers=auth(),
        json={
            "name": "Test DNS",
            "plugin": "test",
            "package": "certbot-dns-test",
            "credentials": {"api_secret": "this-is-a-secret"},
            "options": {},
        },
    )
    assert response.status_code == 200
    with db() as connection:
        stored = connection.execute(
            "SELECT config FROM providers WHERE id = %s", (response.json()["id"],)
        ).fetchone()["config"]
    assert "this-is-a-secret" not in stored
    providers = client.get("/api/providers", headers=auth()).json()
    assert providers[0]["has_credentials"] is True
    assert "this-is-a-secret" not in str(providers)


def test_imported_certificate_is_tracked_with_expiry(client):
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test.example")])
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(private_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(days=60))
        .sign(private_key, hashes.SHA256())
    )
    cert_path = Path(os.environ["DATA_DIR"]) / "monitor.pem"
    cert_path.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    key_path = Path(os.environ["DATA_DIR"]) / "monitor-key.pem"
    key_path.write_text("private key")

    response = client.post(
        "/api/certificates/import",
        headers=auth(),
        json={"name": "Test certificate", "cert_path": str(cert_path), "key_path": str(key_path)},
    )
    assert response.status_code == 200
    tracked = client.get("/api/certificates", headers=auth()).json()[0]
    assert tracked["available"] is True
    assert tracked["managed"] is False
    assert tracked["key_path"] == str(key_path)
    assert 58 <= tracked["days_left"] <= 60


def make_certificate(path: Path, expires_in_days: int = 60, issuer: str | None = None) -> Path:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test.example")])
    issuer_name = (
        x509.Name([x509.NameAttribute(NameOID.ORGANIZATION_NAME, issuer)]) if issuer else subject
    )
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer_name)
        .public_key(private_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(
            now + timedelta(days=expires_in_days - 2)
            if expires_in_days < 0
            else now - timedelta(minutes=1)
        )
        .not_valid_after(now + timedelta(days=expires_in_days))
        .sign(private_key, hashes.SHA256())
    )
    path.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    return path


def create_provider(client, credentials=None):
    response = client.post(
        "/api/providers",
        headers=auth(),
        json={
            "name": "Test DNS",
            "plugin": "test",
            "package": "certbot-dns-test",
            "credentials": {"api_secret": "secret"} if credentials is None else credentials,
            "options": {},
        },
    )
    assert response.status_code == 200
    return response.json()["id"]


def insert_certificate(
    name="managed.example",
    cert_path="/missing/cert.pem",
    key_path="/missing/key.pem",
    deploy_path=None,
    provider_id=1,
):
    with db() as connection:
        [inserted] = connection.execute(
            """INSERT INTO certificates
            (name, domains, cert_path, key_path, deploy_path, managed, provider_id, created_at)
            VALUES (%s, '[]', %s, %s, %s, TRUE, %s, %s) RETURNING id""",
            (
                name,
                cert_path,
                key_path,
                deploy_path,
                provider_id,
                datetime.now(UTC).isoformat(),
            ),
        ).fetchall()
        connection.execute(
            """INSERT INTO renewal_automations (certificate_id, enabled, created_at)
            VALUES (%s, TRUE, %s)""",
            (inserted["id"], datetime.now(UTC).isoformat()),
        )
        return str(inserted["id"])


def test_renewal_automation_crud_keeps_certificate_when_removed(client):
    certificate_id = insert_certificate()
    headers = auth()
    automations = client.get("/api/automations", headers=headers)
    assert automations.status_code == 200
    automation = automations.json()[0]
    assert automation["certificate_id"] == certificate_id
    assert automation["enabled"] is True
    assert automation["certificate"]["id"] == certificate_id

    automation_id = automation["id"]
    details = client.get(f"/api/automations/{automation_id}", headers=headers)
    assert details.status_code == 200
    assert details.json()["id"] == automation_id

    paused = client.put(
        f"/api/automations/{automation_id}", headers=headers, json={"enabled": False}
    )
    assert paused.status_code == 200
    assert paused.json()["enabled"] is False
    paused_list = client.get("/api/automations", headers=headers)
    assert paused_list.json()[0]["enabled"] is False

    removed = client.delete(f"/api/automations/{automation_id}", headers=headers)
    assert removed.status_code == 200
    assert removed.json() == {"status": "deleted"}
    empty_list = client.get("/api/automations", headers=headers)
    assert empty_list.json() == []
    certificates = client.get("/api/certificates", headers=headers).json()
    assert len(certificates) == 1
    assert certificates[0]["id"] == certificate_id
    assert certificates[0]["automation_id"] is None
    assert certificates[0]["automation_enabled"] is False
    missing_automation = client.get(f"/api/automations/{automation_id}", headers=headers)
    assert missing_automation.status_code == 404
    missing_update = client.put(
        f"/api/automations/{automation_id}", headers=headers, json={"enabled": True}
    )
    assert missing_update.status_code == 404
    repeated_delete = client.delete(f"/api/automations/{automation_id}", headers=headers)
    assert repeated_delete.status_code == 404


def test_setup_automation_reactivates_existing_managed_certificate(client):
    certificate_id = insert_certificate()
    headers = auth()
    automation = client.get("/api/automations", headers=headers).json()[0]
    paused = client.put(
        f"/api/automations/{automation['id']}", headers=headers, json={"enabled": False}
    )
    assert paused.json()["enabled"] is False

    response = client.post(f"/api/certificates/{certificate_id}/automation", headers=headers)
    assert response.status_code == 201
    assert response.json()["id"] == automation["id"]
    assert response.json()["enabled"] is True
    missing_setup = client.post(f"/api/certificates/{MISSING_ID}/automation", headers=headers)
    assert missing_setup.status_code == 404


def test_automation_wizard_creates_managed_certificate_and_automation(client, monkeypatch):
    provider_id = create_provider(client)

    def issue(name, domains, email, chosen_provider_id, deploy_path, *args):
        assert name == "wizard.example"
        assert domains == ["wizard.example"]
        assert email == "admin@example.com"
        assert chosen_provider_id == provider_id
        insert_certificate(name=name, deploy_path=deploy_path, provider_id=provider_id)

    monkeypatch.setattr(application, "issue_certificate", issue)
    response = client.post(
        "/api/automations",
        headers=auth(),
        json={
            "name": "wizard.example",
            "domains": ["wizard.example"],
            "email": "admin@example.com",
            "provider_id": provider_id,
            "deploy_path": "/deploy",
            "location": "local",
        },
    )
    assert response.status_code == 201
    automation = response.json()
    assert automation["enabled"] is True
    assert automation["certificate"]["name"] == "wizard.example"
    assert automation["certificate"]["automation_enabled"] is True


def test_automation_creation_reports_missing_database_record(client, monkeypatch):
    async def issue_without_storing(data):
        return None

    monkeypatch.setattr(application, "issue_certificate_request", issue_without_storing)
    response = client.post(
        "/api/automations",
        headers=auth(),
        json={
            "name": "missing.example",
            "domains": ["missing.example"],
            "email": "admin@example.com",
            "provider_id": 1,
        },
    )
    assert response.status_code == 500
    assert response.json()["detail"] == "Renewal automation was not created"


def test_setup_automation_reports_missing_insert_row(monkeypatch):
    class Cursor:
        def __init__(self, row):
            self.row = row

        def fetchone(self):
            return self.row

    class Connection:
        def execute(self, query, params):
            if query.startswith("SELECT id FROM certificates"):
                return Cursor({"id": 1})
            return Cursor(None)

    @contextmanager
    def fake_db():
        yield Connection()

    monkeypatch.setattr(application, "db", fake_db)
    with pytest.raises(application.HTTPException, match="Could not enable renewal automation"):
        application.setup_certificate_automation(1)


def test_certificate_details_reports_missing_and_expired_files(tmp_path):
    missing = {
        "id": 1,
        "name": "missing",
        "domains": "[]",
        "cert_path": str(tmp_path / "missing.pem"),
        "key_path": None,
        "deploy_path": None,
        "managed": 0,
    }
    result = application.certificate_details(missing)
    assert result["available"] is False
    assert result["expires_at"] is None
    assert result["managed"] is False

    expired_path = make_certificate(tmp_path / "expired.pem", -1)
    missing["cert_path"] = str(expired_path)
    missing["managed"] = 1
    result = application.certificate_details(missing)
    assert result["expired"] is True
    assert result["days_left"] == 0
    assert result["managed"] is True


def test_database_rolls_back_exceptions(client):
    def fail_inside_transaction():
        with db() as connection:
            connection.execute(
                "INSERT INTO providers "
                "(name, plugin, package, config) VALUES ('rollback', 'p', 'p', 'x')"
            )
            raise RuntimeError("rollback")

    with pytest.raises(RuntimeError, match="rollback"):
        fail_inside_transaction()
    with db() as connection:
        assert (
            connection.execute("SELECT COUNT(*) AS total FROM providers").fetchone()["total"] == 0
        )


def test_write_credentials_validates_values_and_sets_private_permissions(tmp_path, monkeypatch):
    monkeypatch.setattr(application, "CREDENTIALS_DIR", tmp_path / "secure")
    with pytest.raises(application.HTTPException, match="Invalid DNS credential field"):
        application.write_credentials(1, {"bad key": "secret"})
    with pytest.raises(application.HTTPException, match="Invalid DNS credential field"):
        application.write_credentials(1, {"valid": "secret\ninjected = true"})

    credential_file = application.write_credentials(12, {"api_secret": "a secret"})
    assert credential_file.read_text() == "api_secret = a secret\n"
    assert stat.S_IMODE(credential_file.stat().st_mode) == 0o600
    assert stat.S_IMODE(credential_file.parent.stat().st_mode) == 0o700


def test_ensure_plugin_skips_installed_package_and_installs_missing_one(monkeypatch):
    distribution = Mock()
    monkeypatch.setattr(application.importlib.metadata, "distribution", distribution)
    run = Mock()
    monkeypatch.setattr(application.subprocess, "run", run)
    application.ensure_plugin("already-installed")
    run.assert_not_called()

    distribution.side_effect = application.importlib.metadata.PackageNotFoundError
    run.return_value = subprocess.CompletedProcess([], 0, "", "")
    application.ensure_plugin("missing-plugin")
    assert run.call_args.args[0][3:5] == ["install", "--user"]
    assert run.call_args.args[0][-1] == "missing-plugin"

    run.return_value = subprocess.CompletedProcess([], 1, "", "install failed")
    with pytest.raises(application.HTTPException, match="Could not install DNS plugin"):
        application.ensure_plugin("broken-plugin")


def test_deploy_certificate_copies_files_with_secure_modes(tmp_path):
    cert = tmp_path / "source-cert.pem"
    key = tmp_path / "source-key.pem"
    cert.write_text("certificate")
    key.write_text("private key")
    application.deploy_certificate(cert, key, None)
    with pytest.raises(application.HTTPException, match="Certificate file is missing"):
        application.deploy_certificate(tmp_path / "missing", key, str(tmp_path / "deploy"))

    destination = tmp_path / "deploy"
    application.deploy_certificate(cert, key, str(destination))
    assert (destination / "fullchain.pem").read_text() == "certificate"
    assert (destination / "privkey.pem").read_text() == "private key"
    assert stat.S_IMODE((destination / "fullchain.pem").stat().st_mode) == 0o644
    assert stat.S_IMODE((destination / "privkey.pem").stat().st_mode) == 0o600

    archive = tmp_path / "archive"
    archive.mkdir()
    archived_cert = archive / "cert1.pem"
    archived_key = archive / "privkey1.pem"
    archived_cert.write_text("old certificate")
    archived_key.write_text("old private key")
    (destination / "fullchain.pem").unlink()
    (destination / "privkey.pem").unlink()
    (destination / "fullchain.pem").symlink_to(archived_cert)
    (destination / "privkey.pem").symlink_to(archived_key)
    application.deploy_certificate(cert, key, str(destination))
    assert (destination / "fullchain.pem").is_symlink()
    assert (destination / "privkey.pem").is_symlink()
    assert archived_cert.read_text() == "certificate"
    assert archived_key.read_text() == "private key"


def test_issue_certificate_runs_certbot_and_persists_certificate(client, monkeypatch, tmp_path):
    provider_id = create_provider(client, {"dns_token": "safe"})
    monkeypatch.setattr(application, "ensure_plugin", lambda package: None)
    monkeypatch.setattr(application, "LE_DIR", tmp_path / "letsencrypt")
    commands = []

    def record_run(command, environment):
        commands.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(application, "run_certbot", record_run)
    application.issue_certificate(
        "test.example",
        ["test.example", "*.test.example"],
        "admin@example.test",
        provider_id,
        None,
    )
    assert "--dns-test-credentials" in commands[0]
    assert "-d" in commands[0]
    assert not list(application.CREDENTIALS_DIR.glob("provider-*.ini"))
    managed = client.get("/api/certificates", headers=auth()).json()
    assert managed[0]["managed"] is True
    assert managed[0]["domains"] == ["test.example", "*.test.example"]


def test_initialize_without_a_password_leaves_the_account_to_the_setup_wizard(monkeypatch):
    with db() as connection:
        saved = connection.execute("SELECT * FROM admin_account WHERE id = 1").fetchone()
        connection.execute("DELETE FROM admin_account")
    try:
        monkeypatch.setattr(application, "PASSWORD", "")
        application.initialize()
        with db() as connection:
            assert connection.execute("SELECT * FROM admin_account").fetchall() == []

        monkeypatch.setattr(application, "PASSWORD", "script-made-password")
        application.initialize()
        with db() as connection:
            [created] = connection.execute("SELECT * FROM admin_account").fetchall()
        assert created["username"] == "admin"
        assert created["setup_completed"] is True
        assert application.verify_password("script-made-password", created["password_hash"])

        monkeypatch.setattr(application, "PASSWORD", "a-different-password")
        application.initialize()
        with db() as connection:
            [kept] = connection.execute("SELECT * FROM admin_account").fetchall()
        assert kept["password_hash"] == created["password_hash"]
    finally:
        with db() as connection:
            connection.execute("DELETE FROM admin_account")
            connection.execute(
                "INSERT INTO admin_account (id, password_hash, user_handle, username, "
                "setup_completed) VALUES (%s, %s, %s, %s, %s)",
                (
                    saved["id"],
                    saved["password_hash"],
                    saved["user_handle"],
                    saved["username"],
                    saved["setup_completed"],
                ),
            )


def test_initialize_validates_configuration_and_cleans_stale_credentials(tmp_path, monkeypatch):
    monkeypatch.setattr(application, "KEY", "invalid-key")
    with pytest.raises(RuntimeError, match="APP_ENCRYPTION_KEY must be a valid Fernet key"):
        application.initialize()

    credentials_dir = tmp_path / "credentials"
    monkeypatch.setattr(application, "KEY", Fernet.generate_key().decode())
    monkeypatch.setattr(application, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(application, "CREDENTIALS_DIR", credentials_dir)
    application.initialize()
    assert not credentials_dir.exists()

    credentials_dir.mkdir()
    stale_file = credentials_dir / "provider-99.ini"
    stale_file.write_text("stale")
    (credentials_dir / "keep.txt").write_text("keep")
    application.initialize()
    assert not stale_file.exists()
    assert (credentials_dir / "keep.txt").exists()


def test_issue_certificate_rejects_bad_options_and_cleans_credentials(client, monkeypatch):
    provider_id = create_provider(client)
    with db() as connection:
        encrypted = application.cipher.encrypt(
            json.dumps({"credentials": {}, "options": {"bad option": "value"}}).encode()
        ).decode()
        connection.execute(
            "UPDATE providers SET config = %s WHERE id = %s", (encrypted, provider_id)
        )
    monkeypatch.setattr(application, "ensure_plugin", lambda package: None)
    with pytest.raises(application.HTTPException, match="Invalid DNS plugin option"):
        application.issue_certificate(
            "test.example", ["test.example"], "a@b.test", provider_id, None
        )

    with db() as connection:
        connection.execute(
            "UPDATE providers SET config = %s WHERE id = %s",
            (
                application.cipher.encrypt(b'{"credentials":{},"options":{}}').decode(),
                provider_id,
            ),
        )
    monkeypatch.setattr(
        application,
        "run_certbot",
        lambda command, environment: subprocess.CompletedProcess(command, 1, "", "certbot failed"),
    )
    with pytest.raises(application.HTTPException, match="Certificate issuance failed"):
        application.issue_certificate(
            "test.example", ["test.example"], "a@b.test", provider_id, None
        )
    assert not list(application.CREDENTIALS_DIR.glob("provider-*.ini"))


def test_decrypt_config_rejects_invalid_ciphertext():
    with pytest.raises(application.CredentialsUnreadable):
        application.decrypt_config("not-encrypted")


def test_unreadable_credentials_return_a_server_error_with_a_generic_message():
    handler = application.app.exception_handlers[application.CredentialsUnreadable]
    outcome = asyncio.run(handler(None, application.CredentialsUnreadable()))
    assert outcome.status_code == 500
    assert json.loads(outcome.body) == {"detail": "Could not decrypt saved provider credentials"}


def test_run_renewal_checks_provider_and_supports_force(client, monkeypatch):
    provider_id = create_provider(client)
    certificate_id = insert_certificate(provider_id=provider_id)
    with db() as connection:
        row = connection.execute(
            "SELECT * FROM certificates WHERE id = %s", (certificate_id,)
        ).fetchone()
    monkeypatch.setattr(application, "ensure_plugin", lambda package: None)
    commands = []

    def run(command, environment):
        commands.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(application, "run_certbot", run)
    outcome = application.run_renewal(row)
    assert outcome.returncode == 0
    assert "--force-renewal" not in commands[-1]
    assert "--no-random-sleep-on-renew" not in commands[-1]
    outcome = application.run_renewal(row, True)
    assert outcome.returncode == 0
    assert "--force-renewal" in commands[-1]
    # Someone is waiting for this one, so Certbot must not sit out its random delay first.
    assert "--no-random-sleep-on-renew" in commands[-1]

    with db() as connection:
        connection.execute("DELETE FROM providers")
    with pytest.raises(application.HTTPException, match="DNS provider .* is missing"):
        application.run_renewal(row)


def test_issue_certificate_not_found_and_valid_plugin_options(client, monkeypatch):
    with pytest.raises(application.HTTPException, match="DNS provider not found"):
        application.issue_certificate("missing.example", ["missing.example"], "a@b.test", 999, None)

    provider_id = create_provider(client)
    with db() as connection:
        encrypted = application.cipher.encrypt(
            json.dumps(
                {"credentials": {"token": "secret"}, "options": {"propagation-seconds": "60"}}
            ).encode()
        ).decode()
        connection.execute(
            "UPDATE providers SET config = %s WHERE id = %s", (encrypted, provider_id)
        )
    monkeypatch.setattr(application, "ensure_plugin", lambda package: None)
    command_record = []
    monkeypatch.setattr(
        application,
        "run_certbot",
        lambda command, environment: (
            command_record.append(command) or subprocess.CompletedProcess(command, 0, "", "")
        ),
    )
    application.issue_certificate("valid.example", ["valid.example"], "a@b.test", provider_id, None)
    assert "--dns-test-propagation-seconds" in command_record[0]


def test_renew_due_certificates_skips_not_due_and_handles_failure(client, monkeypatch, capsys):
    provider_id = create_provider(client)
    insert_certificate("future.example", provider_id=provider_id)
    insert_certificate("invalid.example", provider_id=provider_id)
    insert_certificate("due.example", provider_id=provider_id)
    details = iter(
        [
            {"days_left": 90},
            {"days_left": None},
            {"days_left": 2},
        ]
    )
    monkeypatch.setattr(application, "certificate_details", lambda row: next(details))
    calls = []

    def renew(row):
        calls.append(row["name"])
        if row["name"] == "due.example":
            return subprocess.CompletedProcess([], 1, "", "renew failed")
        raise AssertionError("Unexpected renewal")

    monkeypatch.setattr(application, "run_renewal", renew)
    application.renew_due_certificates()
    assert calls == ["due.example"]
    assert "Renewal failed for due.example" in capsys.readouterr().out


def test_renew_due_certificates_only_schedules_enabled_automations(client, monkeypatch):
    provider_id = create_provider(client)
    insert_certificate("active.example", provider_id=provider_id)
    paused_id = insert_certificate("paused.example", provider_id=provider_id)
    with db() as connection:
        connection.execute(
            "UPDATE renewal_automations SET enabled = FALSE WHERE certificate_id = %s",
            (paused_id,),
        )
    monkeypatch.setattr(application, "certificate_details", lambda row: {"days_left": 1})
    renewals = []
    monkeypatch.setattr(
        application,
        "run_renewal",
        lambda row: renewals.append(row["name"]) or subprocess.CompletedProcess([], 0, "", ""),
    )
    monkeypatch.setattr(application, "deliver_certificate", lambda row: None)

    application.renew_due_certificates()

    assert renewals == ["active.example"]


def test_renew_due_certificates_deploys_success_and_logs_exception(client, monkeypatch, capsys):
    provider_id = create_provider(client)
    insert_certificate("success.example", provider_id=provider_id)
    insert_certificate("exception.example", provider_id=provider_id)
    monkeypatch.setattr(application, "certificate_details", lambda row: {"days_left": 1})

    def renew(row):
        if row["name"] == "exception.example":
            raise RuntimeError("renewal crashed")
        return subprocess.CompletedProcess([], 0, "", "")

    deployments = []
    monkeypatch.setattr(application, "run_renewal", renew)
    monkeypatch.setattr(application, "deploy_certificate", lambda *args: deployments.append(args))
    application.renew_due_certificates()
    assert len(deployments) == 1
    assert "Renewal failed for exception.example: renewal crashed" in capsys.readouterr().out


def test_renewal_loop_continues_after_failure(monkeypatch, capsys):
    calls = []

    def renew():
        calls.append(True)
        raise RuntimeError("loop failure")

    async def stop(_):
        raise asyncio.CancelledError

    monkeypatch.setattr(application, "renew_due_certificates", renew)
    monkeypatch.setattr(application.asyncio, "sleep", stop)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(application.renewal_loop())
    assert calls == [True]
    assert "Renewal check failed: loop failure" in capsys.readouterr().out


def test_provider_catalog_and_provider_lifecycle(client, monkeypatch):
    catalog = client.get("/api/providers/catalog", headers=auth())
    assert any(item["plugin"] == "ionos" for item in catalog.json())
    outcome = client.post("/api/providers/999/install", headers=auth())
    assert outcome.status_code == 404

    provider_id = create_provider(client, {})
    assert client.get("/api/providers", headers=auth()).json()[0]["has_credentials"] is False
    installed = Mock()
    monkeypatch.setattr(application, "ensure_plugin", installed)
    assert (
        client.post(f"/api/providers/{provider_id}/install", headers=auth()).json()["status"]
        == "installed"
    )
    installed.assert_called_once_with("certbot-dns-test")

    deleted = client.delete(f"/api/providers/{provider_id}", headers=auth())
    assert deleted.json()["status"] == "deleted"
    outcome = client.delete(f"/api/providers/{provider_id}", headers=auth())
    assert outcome.status_code == 404


def test_provider_cannot_be_deleted_when_used_by_managed_certificate(client):
    provider_id = create_provider(client)
    insert_certificate(provider_id=provider_id)
    response = client.delete(f"/api/providers/{provider_id}", headers=auth())
    assert response.status_code == 409


def test_certificate_import_errors_and_upsert(client, tmp_path, monkeypatch):
    certificate_dir = tmp_path / "mounted-certificates"
    certificate_dir.mkdir()
    monkeypatch.setattr(application, "CERTIFICATES_DIR", certificate_dir)
    headers = auth()
    missing = client.post(
        "/api/certificates/import",
        headers=headers,
        json={"name": "missing", "cert_path": str(certificate_dir / "missing.pem")},
    )
    assert missing.status_code == 422
    invalid = certificate_dir / "invalid.pem"
    invalid.write_text("not a certificate")
    (certificate_dir / "subdirectory").mkdir()
    assert (
        client.post(
            "/api/certificates/import",
            headers=headers,
            json={"name": "invalid", "cert_path": str(invalid)},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/certificates/import",
            headers=headers,
            json={
                "name": "directory",
                "cert_path": str(certificate_dir / "subdirectory"),
            },
        ).status_code
        == 422
    )
    cert_path = make_certificate(certificate_dir / "cert.pem")
    assert (
        client.post(
            "/api/certificates/import",
            headers=headers,
            json={"name": "missing key", "cert_path": str(cert_path), "key_path": "/missing/key"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/certificates/import",
            headers=headers,
            json={"name": "imported", "cert_path": str(cert_path)},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/certificates/import",
            headers=headers,
            json={
                "name": "directory key",
                "cert_path": str(cert_path),
                "key_path": str(certificate_dir / "subdirectory"),
            },
        ).status_code
        == 422
    )
    replacement = make_certificate(certificate_dir / "replacement.pem", 90)
    assert (
        client.post(
            "/api/certificates/import",
            headers=headers,
            json={"name": "imported", "cert_path": str(replacement)},
        ).status_code
        == 200
    )
    tracked = client.get("/api/certificates", headers=headers).json()
    assert len(tracked) == 1
    assert tracked[0]["cert_path"] == str(replacement)

    outside_certificate = make_certificate(tmp_path / "outside.pem")
    escaped_path = certificate_dir / "escaped.pem"
    escaped_path.symlink_to(outside_certificate)
    outside_response = client.post(
        "/api/certificates/import",
        headers=headers,
        json={"name": "outside", "cert_path": str(outside_certificate)},
    )
    symlink_response = client.post(
        "/api/certificates/import",
        headers=headers,
        json={"name": "escaped", "cert_path": str(escaped_path)},
    )
    assert outside_response.status_code == 422
    assert symlink_response.status_code == 422

    archive_dir = certificate_dir / "archive" / "example.test"
    live_dir = certificate_dir / "live" / "example.test"
    archive_dir.mkdir(parents=True)
    live_dir.mkdir(parents=True)
    archived_certificate = make_certificate(archive_dir / "fullchain1.pem")
    (live_dir / "fullchain.pem").symlink_to(archived_certificate)
    live_response = client.post(
        "/api/certificates/import",
        headers=headers,
        json={"name": "live", "cert_path": str(live_dir / "fullchain.pem")},
    )
    assert live_response.status_code == 200
    with db() as connection:
        stored_path = connection.execute(
            "SELECT cert_path FROM certificates WHERE name = 'live'"
        ).fetchone()["cert_path"]
    assert stored_path == str(live_dir / "fullchain.pem")


def test_local_file_browse_lists_directories_and_certificate_files(client, tmp_path, monkeypatch):
    certificate_dir = tmp_path / "browse"
    (certificate_dir / "certs").mkdir(parents=True)
    (certificate_dir / "fullchain.pem").write_text("certificate")
    (certificate_dir / "notes.txt").write_text("not a certificate")
    monkeypatch.setattr(application, "CERTIFICATES_DIR", certificate_dir)

    response = client.get("/api/files/browse", headers=auth())
    assert response.status_code == 200
    body = response.json()
    assert body["path"] == str(certificate_dir)
    assert body["entries"] == [
        {"name": "certs", "path": str(certificate_dir / "certs"), "is_directory": True},
        {
            "name": "fullchain.pem",
            "path": str(certificate_dir / "fullchain.pem"),
            "is_directory": False,
        },
    ]

    directories = client.get(
        "/api/files/browse",
        headers=auth(),
        params={"directories_only": "true"},
    )
    assert directories.json()["entries"] == [
        {"name": "certs", "path": str(certificate_dir / "certs"), "is_directory": True}
    ]

    traversal = client.get(
        "/api/files/browse",
        headers=auth(),
        params={"path": str(certificate_dir / ".." / "outside")},
    )
    assert traversal.status_code == 422

    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()
    (certificate_dir / "outside-link").symlink_to(outside_dir, target_is_directory=True)
    symlink_escape = client.get(
        "/api/files/browse",
        headers=auth(),
        params={"path": str(certificate_dir / "outside-link")},
    )
    assert symlink_escape.status_code == 422

    deployment_dir = tmp_path / "deployment"
    (deployment_dir / "web").mkdir(parents=True)
    monkeypatch.setattr(application, "DEPLOY_DIR", deployment_dir)
    destinations = client.get(
        "/api/files/browse",
        headers=auth(),
        params={"purpose": "deployment", "directories_only": "true"},
    )
    assert destinations.status_code == 200
    assert destinations.json()["path"] == str(deployment_dir)
    assert destinations.json()["entries"] == [
        {"name": "web", "path": str(deployment_dir / "web"), "is_directory": True}
    ]


def test_local_file_browse_opens_a_mounted_certbot_tree_at_live(client, tmp_path, monkeypatch):
    (tmp_path / "live" / "example.com").mkdir(parents=True)
    (tmp_path / "archive").mkdir()
    monkeypatch.setattr(application, "CERTIFICATES_DIR", tmp_path)

    response = client.get("/api/files/browse", headers=auth())
    assert response.status_code == 200
    assert response.json()["path"] == str(tmp_path / "live")
    assert [entry["name"] for entry in response.json()["entries"]] == ["example.com"]

    root = client.get("/api/files/browse", headers=auth(), params={"path": str(tmp_path)})
    assert [entry["name"] for entry in root.json()["entries"]] == ["archive", "live"]


def test_inspect_certificate_suggests_dns_names_for_adoption(client, tmp_path, monkeypatch):
    certificate_dir = tmp_path / "mounted-certificates"
    certificate_dir.mkdir()
    monkeypatch.setattr(application, "CERTIFICATES_DIR", certificate_dir)
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test.example")])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(private_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(days=60))
        .add_extension(
            x509.SubjectAlternativeName(
                [x509.DNSName("test.example"), x509.DNSName("www.test.example")]
            ),
            critical=False,
        )
        .sign(private_key, hashes.SHA256())
    )
    cert_path = certificate_dir / "fullchain.pem"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))

    response = client.post(
        "/api/certificates/inspect",
        headers=auth(),
        json={"cert_path": str(cert_path), "location": "local"},
    )
    assert response.status_code == 200
    assert response.json()["name"] == "test.example"
    assert response.json()["domains"] == ["test.example", "www.test.example"]
    assert response.json()["issuer"]


def test_issue_route_validates_domains_and_calls_issuer(client, monkeypatch):
    assert (
        client.post(
            "/api/certificates/issue",
            headers=auth(),
            json={"name": "a", "domains": ["invalid domain"], "email": "a@b", "provider_id": 1},
        ).status_code
        == 422
    )
    called = []
    monkeypatch.setattr(application, "issue_certificate", lambda *args: called.append(args))
    provider_id = create_provider(client)
    response = client.post(
        "/api/certificates/issue",
        headers=auth(),
        json={
            "name": "example.com",
            "domains": ["EXAMPLE.com", "*.example.com"],
            "email": "admin@example.com",
            "provider_id": provider_id,
            "deploy_path": "/deploy",
        },
    )
    assert response.status_code == 202
    assert called[0][1] == ["example.com", "*.example.com"]
    assert called[0][4] == "/deploy"


def test_issue_route_deploys_to_the_app_tls_directory_when_the_app_serves_it(
    client, monkeypatch, tmp_path
):
    monkeypatch.setattr(application, "APP_TLS_DIR", tmp_path / "active")
    called = []
    monkeypatch.setattr(application, "issue_certificate", lambda *args: called.append(args))
    provider_id = create_provider(client)
    response = client.post(
        "/api/certificates/issue",
        headers=auth(),
        json={
            "name": "app.example.com",
            "domains": ["app.example.com"],
            "email": "admin@example.com",
            "provider_id": provider_id,
            "deploy_path": "/deploy",
            "serve_app": True,
        },
    )
    assert response.status_code == 202
    assert called[0][4] == str(tmp_path / "active")

    insert_certificate(name="app.example.com", provider_id=provider_id)
    insert_certificate(name="own", provider_id=provider_id, deploy_path=str(tmp_path / "active"))
    listed = {c["name"]: c for c in client.get("/api/certificates", headers=auth()).json()}
    assert listed["own"]["serves_app"] is True
    assert listed["app.example.com"]["serves_app"] is False


def test_renew_route_success_errors_and_not_found(client, monkeypatch):
    outcome = client.post(f"/api/certificates/{MISSING_ID}/renew", headers=auth())
    assert outcome.status_code == 404
    provider_id = create_provider(client)
    certificate_id = insert_certificate(provider_id=provider_id)
    monkeypatch.setattr(
        application,
        "run_renewal",
        lambda row, force: subprocess.CompletedProcess([], 0, "", ""),
    )
    deployments = []
    monkeypatch.setattr(application, "deploy_certificate", lambda *args: deployments.append(args))
    response = client.post(f"/api/certificates/{certificate_id}/renew", headers=auth())
    assert response.status_code == 200
    assert len(deployments) == 1

    monkeypatch.setattr(
        application,
        "run_renewal",
        lambda row, force: subprocess.CompletedProcess([], 1, "", "renew failed"),
    )
    response = client.post(f"/api/certificates/{certificate_id}/renew", headers=auth())
    assert response.status_code == 502


def test_delete_certificate_and_health(client):
    certificate_id = insert_certificate()
    outcome = client.delete(f"/api/certificates/{certificate_id}", headers=auth())
    assert outcome.status_code == 200
    outcome = client.delete(f"/api/certificates/{MISSING_ID}", headers=auth())
    assert outcome.status_code == 404
    assert client.get("/api/health").status_code == 401
    assert client.get("/api/health", headers=auth()).json() == {
        "status": "ok",
        "version": application.APP_VERSION,
    }
    assert application.APP_VERSION == "1.1.7"


def test_status_reports_runtime_versions_and_component_health(client, monkeypatch):
    monkeypatch.setattr(application.Path, "read_text", lambda _path: "123")
    monkeypatch.setattr(application.os, "kill", lambda _pid, _signal: None)
    monkeypatch.setattr(
        application.subprocess,
        "run",
        lambda *_args, **_kwargs: Mock(
            returncode=0, stderr="nginx version: nginx/1.29.0", stdout=""
        ),
    )
    monkeypatch.setattr(application.importlib.metadata, "version", lambda _package: "5.2.0")

    response = client.get("/api/status", headers=auth())

    assert response.status_code == 200
    report = response.json()
    components = {component["name"]: component for component in report["components"]}
    assert report["overall_status"] == "operational"
    assert report["checked_at"]
    assert components["LetsRenew"]["version"] == application.APP_VERSION
    assert components["API"]["version"] == "5.2.0"
    assert components["PostgreSQL"]["status"] == "operational"
    assert components["PostgreSQL"]["version"]
    assert components["nginx"]["version"] == "nginx/1.29.0"
    assert components["Python"]["version"]
    assert components["Certbot"]["version"] == "5.2.0"


def test_status_reports_database_failure_as_degraded(client, monkeypatch):
    headers = auth()
    monkeypatch.setattr(application, "session_is_valid", lambda _token: True)
    monkeypatch.setattr(
        application,
        "db",
        Mock(side_effect=application.psycopg.OperationalError("database unavailable")),
    )

    response = client.get("/api/status", headers=headers)

    assert response.status_code == 200
    report = response.json()
    database = next(
        component for component in report["components"] if component["name"] == "PostgreSQL"
    )
    assert report["overall_status"] == "degraded"
    assert database["status"] == "down"
    assert database["version"] is None


def test_status_handles_empty_database_version_result(client, monkeypatch):
    headers = auth()
    monkeypatch.setattr(application, "session_is_valid", lambda _token: True)

    @contextmanager
    def empty_database():
        yield Mock(execute=Mock(return_value=Mock(fetchone=Mock(return_value=None))))

    monkeypatch.setattr(application, "db", empty_database)

    response = client.get("/api/status", headers=headers)

    assert response.status_code == 200
    report = response.json()
    database = next(
        component for component in report["components"] if component["name"] == "PostgreSQL"
    )
    assert database["status"] == "down"
    assert database["version"] is None


def test_status_handles_permission_limited_nginx_and_missing_certbot(client, monkeypatch):
    monkeypatch.setattr(application.Path, "read_text", lambda _path: "123")

    def denied_signal(_pid, _signal):
        raise PermissionError("signal permission denied")

    monkeypatch.setattr(application.os, "kill", denied_signal)
    monkeypatch.setattr(
        application.subprocess,
        "run",
        lambda *_args, **_kwargs: Mock(returncode=1, stderr="", stdout=""),
    )

    def installed_version(package):
        if package == "certbot":
            raise application.importlib.metadata.PackageNotFoundError(package)
        return "0.135.0"

    monkeypatch.setattr(application.importlib.metadata, "version", installed_version)

    response = client.get("/api/status", headers=auth())

    assert response.status_code == 200
    report = response.json()
    components = {component["name"]: component for component in report["components"]}
    assert report["overall_status"] == "degraded"
    assert components["nginx"]["status"] == "operational"
    assert components["nginx"]["version"] is None
    assert components["Certbot"]["status"] == "unavailable"


def test_static_file_mount_uses_existing_directory(tmp_path):
    static_dir = tmp_path / "static"
    static_dir.mkdir()
    target_app = application.FastAPI()
    application.mount_static_files(target_app, static_dir)
    assert target_app.routes[-1].path == ""

    empty_app = application.FastAPI()
    application.mount_static_files(empty_app, tmp_path / "missing")
    assert len(empty_app.routes) == 4


def make_legacy_database(path, with_rows=True):
    legacy = sqlite3.connect(path)
    legacy.execute(
        "CREATE TABLE providers (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, "
        "plugin TEXT NOT NULL, package TEXT NOT NULL, config TEXT NOT NULL)"
    )
    legacy.execute(
        "CREATE TABLE certificates (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL "
        "UNIQUE, domains TEXT NOT NULL, cert_path TEXT NOT NULL, key_path TEXT, deploy_path TEXT, "
        "managed INTEGER NOT NULL DEFAULT 0, provider_id INTEGER, created_at TEXT NOT NULL)"
    )
    if with_rows:
        legacy.execute(
            "INSERT INTO providers VALUES (7, 'Old DNS', 'test', 'certbot-dns-test', 'sealed')"
        )
        legacy.execute(
            "INSERT INTO certificates VALUES "
            "(4, 'old.example', '[\"old.example\"]', '/c/f.pem', '/c/k.pem', '/d', 1, 7, 'then')"
        )
    legacy.commit()
    legacy.close()


def test_initialize_imports_a_version_1_0_0_sqlite_database_once(client, tmp_path, monkeypatch):
    legacy_path = tmp_path / "letsrenew.sqlite3"
    make_legacy_database(legacy_path)
    monkeypatch.setattr(application, "LEGACY_SQLITE_PATH", legacy_path)
    application.initialize()

    with db() as connection:
        provider = connection.execute("SELECT * FROM providers").fetchone()
        certificate = connection.execute("SELECT * FROM certificates").fetchone()
        [next_provider] = connection.execute(
            "INSERT INTO providers (name, plugin, package, config) "
            "VALUES ('New', 'p', 'p', 'x') RETURNING id"
        ).fetchall()
    assert provider["config"] == "sealed"
    assert certificate["managed"] is True
    assert certificate["provider_id"] == 7
    assert next_provider["id"] == 8
    assert not legacy_path.exists()
    assert legacy_path.with_suffix(".sqlite3.migrated").exists()


def test_initialize_leaves_a_sqlite_database_alone_when_postgres_has_rows(
    client, tmp_path, monkeypatch
):
    create_provider(client)
    legacy_path = tmp_path / "letsrenew.sqlite3"
    make_legacy_database(legacy_path)
    monkeypatch.setattr(application, "LEGACY_SQLITE_PATH", legacy_path)
    application.initialize()

    with db() as connection:
        names = [row["name"] for row in connection.execute("SELECT name FROM providers")]
    assert "Old DNS" not in names
    assert legacy_path.exists()


def test_settings_have_defaults_and_are_saved(client):
    defaults = {
        "acme_email": "",
        "acme_staging": False,
        "renew_before_days": 14,
        "remote_certificate_directory": "/etc/letsencrypt/live",
        "allow_remote_commands": False,
        "hook_timeout_seconds": 30,
    }
    assert client.get("/api/settings", headers=auth()).json() == defaults
    changes = {
        "acme_email": "admin@example.test",
        "acme_staging": True,
        "renew_before_days": 21,
        "remote_certificate_directory": "/srv/certs",
        "allow_remote_commands": True,
        "hook_timeout_seconds": 60,
    }
    saved = client.put("/api/settings", headers=auth(), json=changes)
    assert saved.status_code == 200
    assert saved.json() == changes
    assert client.get("/api/settings", headers=auth()).json() == changes
    client.put("/api/settings", headers=auth(), json={"acme_email": ""})
    assert client.get("/api/settings", headers=auth()).json() == {**defaults, "acme_email": ""}


@pytest.mark.parametrize(
    "payload",
    [
        {"acme_email": "not-an-email"},
        {"renew_before_days": 0},
        {"renew_before_days": 90},
        {"remote_certificate_directory": "relative/path"},
        {"hook_timeout_seconds": 4},
        {"hook_timeout_seconds": 301},
    ],
)
def test_settings_reject_invalid_values(client, payload):
    response = client.put("/api/settings", headers=auth(), json=payload)
    assert response.status_code == 422


def test_issue_uses_the_saved_account_email_and_staging(client, monkeypatch):
    provider_id = create_provider(client)
    issued = []
    monkeypatch.setattr(application, "issue_certificate", lambda *args: issued.append(args))
    body = {"name": "a.example", "domains": ["a.example"], "provider_id": provider_id}

    missing = client.post("/api/certificates/issue", headers=auth(), json=body)
    assert missing.status_code == 422
    assert "Settings" in missing.json()["detail"]
    assert not issued

    client.put("/api/settings", headers=auth(), json={"acme_email": "saved@example.test"})
    response = client.post("/api/certificates/issue", headers=auth(), json=body)
    assert response.status_code == 202
    assert issued[-1][2] == "saved@example.test"
    client.post(
        "/api/certificates/issue", headers=auth(), json={**body, "email": "own@example.test"}
    )
    assert issued[-1][2] == "own@example.test"


def test_staging_setting_adds_the_certbot_staging_flag(client, monkeypatch, tmp_path):
    provider_id = create_provider(client)
    monkeypatch.setattr(application, "ensure_plugin", lambda package: None)
    monkeypatch.setattr(application, "LE_DIR", tmp_path / "letsencrypt")
    commands = []

    def record(command, environment):
        commands.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(application, "run_certbot", record)
    application.issue_certificate("one.example", ["one.example"], "a@b.test", provider_id, None)
    client.put("/api/settings", headers=auth(), json={"acme_staging": True})
    application.issue_certificate("two.example", ["two.example"], "a@b.test", provider_id, None)
    assert "--staging" not in commands[0]
    assert "--staging" in commands[1]


def test_renewal_threshold_comes_from_the_settings(client, monkeypatch):
    provider_id = create_provider(client)
    insert_certificate("soon.example", provider_id=provider_id)
    monkeypatch.setattr(application, "certificate_details", lambda row: {"days_left": 20})
    renewed = []

    def renew(row):
        renewed.append(row["name"])
        return subprocess.CompletedProcess([], 1, "", "failed")

    monkeypatch.setattr(application, "run_renewal", renew)
    client.put("/api/settings", headers=auth(), json={"renew_before_days": 10})
    application.renew_due_certificates()
    assert renewed == []
    client.put("/api/settings", headers=auth(), json={"renew_before_days": 25})
    application.renew_due_certificates()
    assert renewed == ["soon.example"]


def test_provider_catalog_describes_the_credential_fields(client):
    catalog = client.get("/api/providers/catalog", headers=auth()).json()
    by_plugin = {item["plugin"]: item for item in catalog}
    assert {"ionos", "route53", "cloudflare"} <= set(by_plugin)
    assert all(item["fields"] for item in catalog)
    assert by_plugin["route53"]["mode"] == "env"
    assert by_plugin["ionos"]["fields"][1] == {
        "key": "dns_ionos_secret",
        "label": "API key secret",
        "secret": True,
        "optional": False,
    }


def test_prepare_credentials_for_each_plugin_style(tmp_path, monkeypatch):
    monkeypatch.setattr(application, "CREDENTIALS_DIR", tmp_path / "secure")
    ionos, environment = application.prepare_credentials(
        2, "ionos", {"dns_ionos_prefix": "prefix", "dns_ionos_secret": "secret"}
    )
    assert ionos is not None
    assert ionos.read_text() == (
        "dns_ionos_prefix = prefix\n"
        "dns_ionos_secret = secret\n"
        "dns_ionos_endpoint = https://api.hosting.ionos.com\n"
    )
    assert environment == {}

    custom_ionos, _ = application.prepare_credentials(
        6,
        "ionos",
        {
            "dns_ionos_prefix": "prefix",
            "dns_ionos_secret": "secret",
            "dns_ionos_endpoint": "https://custom.ionos.example",
        },
    )
    assert custom_ionos is not None
    assert "dns_ionos_endpoint = https://custom.ionos.example\n" in custom_ionos.read_text()

    ini, environment = application.prepare_credentials(
        3, "cloudflare", {"dns_cloudflare_api_token": "token"}
    )
    assert ini is not None
    assert ini.read_text() == "dns_cloudflare_api_token = token\n"
    assert environment == {}

    none, environment = application.prepare_credentials(
        4,
        "route53",
        {"aws_access_key_id": "AKIA", "aws_secret_access_key": "secret", "ignored": "x"},
    )
    assert none is None
    assert environment == {"AWS_ACCESS_KEY_ID": "AKIA", "AWS_SECRET_ACCESS_KEY": "secret"}

    document = '{"type": "service_account"}'
    google, environment = application.prepare_credentials(
        5, "google", {"service_account_json": document}
    )
    assert google is not None
    assert google.read_text() == document
    assert stat.S_IMODE(google.stat().st_mode) == 0o600
    assert environment == {}


def test_route53_certbot_gets_aws_environment_and_no_credentials_file(
    client, monkeypatch, tmp_path
):
    client.post(
        "/api/providers",
        headers=auth(),
        json={
            "name": "AWS",
            "plugin": "route53",
            "package": "certbot-dns-route53",
            "credentials": {"aws_access_key_id": "AKIA", "aws_secret_access_key": "secret"},
        },
    )
    monkeypatch.setattr(application, "ensure_plugin", lambda package: None)
    monkeypatch.setattr(application, "LE_DIR", tmp_path / "letsencrypt")
    seen = []

    def record(command, environment):
        seen.append((command, environment))
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(application, "run_certbot", record)
    application.issue_certificate("aws.example", ["aws.example"], "a@b.test", 1, None)
    command, environment = seen[0]
    assert "dns-route53" in command
    assert not any(part.startswith("--dns-route53-credentials") for part in command)
    assert environment["AWS_ACCESS_KEY_ID"] == "AKIA"
    with db() as connection:
        row = connection.execute("SELECT * FROM certificates WHERE name = 'aws.example'").fetchone()
    application.run_renewal(row)
    assert seen[-1][1]["AWS_SECRET_ACCESS_KEY"] == "secret"


REMOTE = {
    "name": "web-1",
    "host": "web1.example.test",
    "port": 2222,
    "username": "deploy",
    "auth_method": "key",
    "private_key": "-----BEGIN OPENSSH PRIVATE KEY-----\nsecret-key-material\n",
    "passphrase": "the-passphrase",
}


def test_remote_connections_are_saved_with_encrypted_secrets(client):
    created = client.post("/api/remote-connections", headers=auth(), json=REMOTE)
    assert created.status_code == 200
    with db() as connection:
        stored = connection.execute("SELECT * FROM remote_connections").fetchone()
    assert "secret-key-material" not in str(dict(stored))
    assert "the-passphrase" not in str(dict(stored))

    listed = client.get("/api/remote-connections", headers=auth()).json()
    assert listed == [
        {
            "id": created.json()["id"],
            "name": "web-1",
            "host": "web1.example.test",
            "port": 2222,
            "username": "deploy",
            "auth_method": "key",
            "key_path": None,
            "has_password": False,
            "has_private_key": True,
            "has_passphrase": True,
            "host_key_type": None,
            "host_key_fingerprint": None,
        }
    ]
    assert "secret-key-material" not in str(listed)


def test_remote_connection_update_keeps_secrets_unless_replaced(client):
    identifier = client.post("/api/remote-connections", headers=auth(), json=REMOTE).json()["id"]
    url = f"/api/remote-connections/{identifier}"
    kept = {key: value for key, value in REMOTE.items() if key not in ("private_key", "passphrase")}
    response = client.put(url, headers=auth(), json={**kept, "port": 22})
    assert response.status_code == 200
    summary = client.get("/api/remote-connections", headers=auth()).json()[0]
    assert summary["port"] == 22
    assert summary["has_private_key"] is True
    assert summary["has_passphrase"] is True

    switched = {**kept, "auth_method": "password", "password": "pw"}
    response = client.put(url, headers=auth(), json=switched)
    assert response.status_code == 200
    summary = client.get("/api/remote-connections", headers=auth()).json()[0]
    assert (summary["has_password"], summary["has_private_key"]) == (True, False)
    assert summary["has_passphrase"] is False


def test_remote_connection_can_use_a_key_file(client, key_folder):
    key_file = key_folder / "id_ed25519"
    key_text = io.StringIO()
    paramiko.ECDSAKey.generate().write_private_key(key_text)
    key_file.write_text(key_text.getvalue())
    body = {**REMOTE, "private_key": "", "passphrase": "", "key_path": str(key_file)}
    response = client.post("/api/remote-connections", headers=auth(), json=body)
    assert response.status_code == 200
    summary = client.get("/api/remote-connections", headers=auth()).json()[0]
    assert summary["key_path"] == str(key_file)
    assert summary["has_private_key"] is False


def test_remote_connection_validation_and_conflicts(client):
    url = "/api/remote-connections"
    no_key = {**REMOTE, "private_key": "", "passphrase": ""}
    response = client.post(url, headers=auth(), json=no_key)
    assert response.status_code == 422
    no_password = {**REMOTE, "auth_method": "password", "private_key": ""}
    response = client.post(url, headers=auth(), json=no_password)
    assert response.status_code == 422
    for bad in (
        {"host": "bad host"},
        {"host": "-leading.example"},
        {"port": 0},
        {"port": 70000},
        {"username": "root; rm"},
        {"auth_method": "token"},
        {"key_path": "relative/key"},
    ):
        response = client.post(url, headers=auth(), json={**REMOTE, **bad})
        assert response.status_code == 422

    first = client.post(url, headers=auth(), json=REMOTE).json()["id"]
    response = client.post(url, headers=auth(), json=REMOTE)
    assert response.status_code == 409
    other = client.post(url, headers=auth(), json={**REMOTE, "name": "web-2"}).json()["id"]
    renamed = client.put(f"{url}/{other}", headers=auth(), json=REMOTE)
    assert renamed.status_code == 409
    response = client.put(f"{url}/{first}", headers=auth(), json=no_key)
    assert response.status_code == 200
    response = client.put(f"{url}/999", headers=auth(), json=REMOTE)
    assert response.status_code == 404


def test_remote_connection_delete(client):
    identifier = client.post("/api/remote-connections", headers=auth(), json=REMOTE).json()["id"]
    response = client.delete(f"/api/remote-connections/{identifier}", headers=auth())
    assert response.status_code == 200
    response = client.delete(f"/api/remote-connections/{identifier}", headers=auth())
    assert response.status_code == 404
    assert client.get("/api/remote-connections", headers=auth()).json() == []
    outcome = client.get("/api/remote-connections")
    assert outcome.status_code == 401


def test_provider_can_be_disabled_and_enabled(client):
    provider_id = create_provider(client)
    assert client.get("/api/providers", headers=auth()).json()[0]["enabled"] is True
    response = client.put(
        f"/api/providers/{provider_id}/enabled", headers=auth(), json={"enabled": False}
    )
    assert response.json() == {"status": "updated"}
    assert client.get("/api/providers", headers=auth()).json()[0]["enabled"] is False
    assert (
        client.put("/api/providers/999/enabled", headers=auth(), json={"enabled": True}).status_code
        == 404
    )


def test_issue_refuses_missing_or_disabled_provider(client, monkeypatch):
    called = []
    monkeypatch.setattr(application, "issue_certificate", lambda *args: called.append(args))
    body = {"name": "example.com", "domains": ["example.com"], "email": "admin@example.com"}
    assert (
        client.post(
            "/api/certificates/issue", headers=auth(), json={**body, "provider_id": 999}
        ).status_code
        == 404
    )
    provider_id = create_provider(client)
    client.put(f"/api/providers/{provider_id}/enabled", headers=auth(), json={"enabled": False})
    response = client.post(
        "/api/certificates/issue", headers=auth(), json={**body, "provider_id": provider_id}
    )
    assert response.status_code == 409
    assert called == []


def test_change_destination_copies_the_files_now_and_saves_them(client, tmp_path):
    cert_file = tmp_path / "cert.pem"
    key_file = tmp_path / "key.pem"
    cert_file.write_text("certificate")
    key_file.write_text("private key")
    certificate_id = insert_certificate(
        cert_path=str(cert_file), key_path=str(key_file), provider_id=create_provider(client)
    )
    copy_dir = tmp_path / "copy"
    response = client.put(
        f"/api/certificates/{certificate_id}/destination",
        headers=auth(),
        json={"location": "local", "deploy_path": str(copy_dir)},
    )
    assert response.json() == {"status": "copied"}
    assert (copy_dir / "fullchain.pem").read_text() == "certificate"
    assert (copy_dir / "privkey.pem").read_text() == "private key"
    saved = client.get("/api/certificates", headers=auth()).json()[0]
    assert saved["deploy_path"] == str(copy_dir)

    cleared = client.put(
        f"/api/certificates/{certificate_id}/destination",
        headers=auth(),
        json={"location": "local", "deploy_path": ""},
    )
    assert cleared.status_code == 200
    assert client.get("/api/certificates", headers=auth()).json()[0]["deploy_path"] is None


def test_change_destination_to_remote_uses_the_trusted_connection(client, monkeypatch, tmp_path):
    cert_file = tmp_path / "cert.pem"
    key_file = tmp_path / "key.pem"
    certificate_id = insert_certificate(
        cert_path=str(cert_file), key_path=str(key_file), provider_id=create_provider(client)
    )
    trusted = Mock(return_value={"id": 7})
    copied = Mock()
    monkeypatch.setattr(application, "load_trusted_connection", trusted)
    monkeypatch.setattr(application, "deploy_remote_certificate", copied)
    response = client.put(
        f"/api/certificates/{certificate_id}/destination",
        headers=auth(),
        json={
            "location": "remote",
            "deploy_path": "/ignored",
            "remote_connection_id": 7,
            "remote_deploy_path": "/etc/ssl/example",
        },
    )
    assert response.status_code == 200
    trusted.assert_called_once_with(7)
    copied.assert_called_once_with(7, "/etc/ssl/example", cert_file, key_file)
    saved = client.get("/api/certificates", headers=auth()).json()[0]
    assert saved["location"] == "remote"
    assert saved["deploy_path"] is None
    assert saved["remote_connection_id"] == 7
    assert saved["remote_deploy_path"] == "/etc/ssl/example"


def test_change_destination_rejects_unknown_and_app_serving_certificates(client, tmp_path):
    body = {"location": "local", "deploy_path": str(tmp_path)}
    assert (
        client.put(
            f"/api/certificates/{MISSING_ID}/destination", headers=auth(), json=body
        ).status_code
        == 404
    )
    serving = insert_certificate(deploy_path=str(application.APP_TLS_DIR))
    response = client.put(f"/api/certificates/{serving}/destination", headers=auth(), json=body)
    assert response.status_code == 409

    plain = insert_certificate(name="plain.example", provider_id=create_provider(client))
    incomplete = {"location": "remote", "remote_connection_id": 7}
    response = client.put(f"/api/certificates/{plain}/destination", headers=auth(), json=incomplete)
    assert response.status_code == 422
    missing = {"location": "remote", "remote_connection_id": 999, "remote_deploy_path": "/x"}
    response = client.put(f"/api/certificates/{plain}/destination", headers=auth(), json=missing)
    assert response.status_code == 404


def save_account_email(client, email="admin@example.com"):
    response = client.put(
        "/api/settings",
        headers=auth(),
        json={"acme_email": email, "acme_staging": False, "renew_before_days": 30},
    )
    assert response.status_code == 200


def test_renew_many_renews_each_certificate_with_the_chosen_provider(client, monkeypatch):
    save_account_email(client)
    provider_id = create_provider(client)
    first = insert_certificate(name="one.example", provider_id=create_provider(client))
    second = insert_certificate(name="two.example", provider_id=create_provider(client))
    calls = []
    monkeypatch.setattr(application, "issue_certificate", lambda *args: calls.append(args))
    response = client.post(
        "/api/certificates/renew-many",
        headers=auth(),
        json={"certificate_ids": [first, second], "provider_id": provider_id},
    )
    assert response.status_code == 200
    assert response.json()["results"] == [
        {"id": first, "name": "one.example", "status": "renewed", "detail": ""},
        {"id": second, "name": "two.example", "status": "renewed", "detail": ""},
    ]
    assert [call[0] for call in calls] == ["one.example", "two.example"]
    assert calls[0][1:5] == ([], "admin@example.com", provider_id, None)


def test_renew_many_reports_each_failure_and_keeps_going(client, monkeypatch):
    save_account_email(client)
    provider_id = create_provider(client)
    failing = insert_certificate(name="bad.example", provider_id=provider_id)
    broken = insert_certificate(name="broken.example", provider_id=provider_id)
    working = insert_certificate(name="good.example", provider_id=provider_id)
    unmanaged = insert_certificate(name="imported.example", provider_id=provider_id)
    with db() as connection:
        connection.execute("UPDATE certificates SET managed = FALSE WHERE id = %s", (unmanaged,))

    def issue(name, *args):
        if name == "bad.example":
            raise application.HTTPException(502, "DNS plugin failed")
        if name == "broken.example":
            raise RuntimeError("disk full")

    monkeypatch.setattr(application, "issue_certificate", issue)
    response = client.post(
        "/api/certificates/renew-many",
        headers=auth(),
        json={
            "certificate_ids": [failing, broken, working, unmanaged, MISSING_ID],
            "provider_id": provider_id,
        },
    )
    results = response.json()["results"]
    assert [item["status"] for item in results] == [
        "failed",
        "failed",
        "renewed",
        "failed",
        "failed",
    ]
    assert results[0]["detail"] == "DNS plugin failed"
    # Unexpected errors are logged on the server and kept from the client.
    assert results[1]["detail"] == "Renewal failed. See the server log for details."
    assert results[3]["detail"] == "Not a managed certificate"


def test_renew_many_copies_remote_certificates_to_their_connection(client, monkeypatch):
    save_account_email(client)
    provider_id = create_provider(client)
    certificate_id = insert_certificate(name="remote.example", provider_id=provider_id)
    with db() as connection:
        connection.execute(
            "UPDATE certificates SET location = 'remote', remote_connection_id = 7, "
            "remote_deploy_path = '/etc/ssl/remote' WHERE id = %s",
            (certificate_id,),
        )
    calls = []
    monkeypatch.setattr(application, "issue_certificate", lambda *args: calls.append(args))
    client.post(
        "/api/certificates/renew-many",
        headers=auth(),
        json={"certificate_ids": [certificate_id], "provider_id": provider_id},
    )
    assert calls[0][5:] == (7, "/etc/ssl/remote")


def test_renew_many_validates_the_provider_and_the_email(client, monkeypatch):
    provider_id = create_provider(client)
    certificate_id = insert_certificate(provider_id=provider_id)
    body = {"certificate_ids": [certificate_id], "provider_id": provider_id}
    assert (
        client.post(
            "/api/certificates/renew-many",
            headers=auth(),
            json={**body, "provider_id": 999},
        ).status_code
        == 404
    )
    client.put(f"/api/providers/{provider_id}/enabled", headers=auth(), json={"enabled": False})
    outcome = client.post("/api/certificates/renew-many", headers=auth(), json=body)
    assert outcome.status_code == 409
    client.put(f"/api/providers/{provider_id}/enabled", headers=auth(), json={"enabled": True})
    outcome = client.post("/api/certificates/renew-many", headers=auth(), json=body)
    assert outcome.status_code == 422
    assert (
        client.post(
            "/api/certificates/renew-many",
            headers=auth(),
            json={"certificate_ids": [], "provider_id": provider_id},
        ).status_code
        == 422
    )
