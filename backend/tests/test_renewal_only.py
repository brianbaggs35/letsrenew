"""Setting up automatic renewal of a tracked certificate without issuing a new one."""

import json
import subprocess

import app as application
import pytest
from app import db
from test_app import auth, create_provider, make_certificate
from test_remote import trusted_connection


@pytest.fixture
def certbot(monkeypatch):
    """Certbot that writes the files it would issue; records the commands it was given."""
    commands = []

    def run(command, environment):
        commands.append(command)
        name = command[command.index("--cert-name") + 1]
        live = application.LE_DIR / "live" / name
        live.mkdir(parents=True, exist_ok=True)
        make_certificate(live / "fullchain.pem", expires_in_days=90)
        (live / "privkey.pem").write_text("new private key")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(application, "ensure_plugin", lambda package: None)
    monkeypatch.setattr(application, "run_certbot", run)
    return commands


def track(client, tmp_path, name="old.example", days=60):
    certificate = make_certificate(application.CERTIFICATES_DIR / f"{name}.pem", days)
    key = application.CERTIFICATES_DIR / f"{name}.key"
    key.write_text("old private key")
    response = client.post(
        "/api/certificates/import",
        headers=auth(),
        json={"name": name, "cert_path": str(certificate), "key_path": str(key)},
    )
    assert response.status_code == 200, response.text
    return certificate_named(client, name)["id"]


def certificate_named(client, name):
    listed = client.get("/api/certificates", headers=auth()).json()
    return next(item for item in listed if item["name"] == name)


def set_up(client, certificate_id, provider_id, **overrides):
    body = {
        "name": "old.example",
        "domains": ["old.example"],
        "email": "admin@example.com",
        "provider_id": provider_id,
        "deploy_path": None,
        **overrides,
    }
    return client.post(
        f"/api/certificates/{certificate_id}/renewal-only", headers=auth(), json=body
    )


def test_setting_up_renewal_only_issues_nothing_and_keeps_the_files(client, tmp_path, certbot):
    provider_id = create_provider(client)
    certificate_id = track(client, tmp_path)
    before = certificate_named(client, "old.example")

    response = set_up(client, certificate_id, provider_id)

    assert response.status_code == 201, response.text
    assert response.json()["enabled"] is True
    saved = certificate_named(client, "old.example")
    assert saved["managed"] is True
    assert saved["pending_issue"] is True
    assert saved["cert_path"] == before["cert_path"]
    assert saved["expires_at"] == before["expires_at"]
    assert saved["domains"] == ["old.example"]
    assert "account_email" not in saved
    assert certbot == []


def test_the_first_renewal_issues_the_certificate_and_ends_the_wait(
    client, tmp_path, certbot, deploy_dir
):
    provider_id = create_provider(client)
    certificate_id = track(client, tmp_path)
    target = deploy_dir / "old.example"
    set_up(client, certificate_id, provider_id, deploy_path=str(target))

    response = client.post(f"/api/certificates/{certificate_id}/renew", headers=auth())

    assert response.status_code == 200, response.text
    assert response.json() == {"status": "renewed", "hooks": []}
    assert certbot[0][1] == "certonly"
    assert certbot[0][certbot[0].index("--email") + 1] == "admin@example.com"
    saved = certificate_named(client, "old.example")
    assert saved["id"] == certificate_id
    assert saved["pending_issue"] is False
    assert saved["cert_path"].startswith(str(application.LE_DIR))
    assert (target / "privkey.pem").read_text() == "new private key"


@pytest.mark.parametrize(("days", "issued"), [(60, False), (10, True)])
def test_automatic_renewal_waits_for_the_renewal_window(client, tmp_path, certbot, days, issued):
    provider_id = create_provider(client)
    certificate_id = track(client, tmp_path, days=days)
    set_up(client, certificate_id, provider_id)

    application.renew_due_certificates()

    assert bool(certbot) is issued
    assert certificate_named(client, "old.example")["pending_issue"] is not issued


def test_the_email_saved_in_settings_is_used_when_none_was_given(client, tmp_path, certbot):
    provider_id = create_provider(client)
    certificate_id = track(client, tmp_path, days=1)
    client.put(
        "/api/settings",
        headers=auth(),
        json={"acme_email": "saved@example.com", "acme_staging": False, "renew_before_days": 14},
    )
    set_up(client, certificate_id, provider_id, email=None)

    application.renew_due_certificates()

    assert certbot[0][certbot[0].index("--email") + 1] == "saved@example.com"


def test_the_first_renewal_needs_an_email(client, tmp_path, certbot):
    provider_id = create_provider(client)
    certificate_id = track(client, tmp_path)
    set_up(client, certificate_id, provider_id)
    with db() as connection:
        connection.execute("UPDATE certificates SET account_email = NULL")

    response = client.post(f"/api/certificates/{certificate_id}/renew", headers=auth())

    assert response.status_code == 422
    assert certbot == []


def test_a_missing_existing_file_is_reported_instead_of_renewed(client, tmp_path, certbot):
    provider_id = create_provider(client)
    certificate_id = track(client, tmp_path, name="gone.example", days=1)
    set_up(client, certificate_id, provider_id, name="gone.example")
    (application.CERTIFICATES_DIR / "gone.example.pem").unlink()

    application.renew_due_certificates()

    assert certbot == []
    logs = client.get("/api/logs", headers=auth(), params={"level": "warning"}).json()["logs"]
    assert "can't be read" in logs[0]["message"]


def test_a_new_name_replaces_the_tracked_one(client, tmp_path, certbot):
    provider_id = create_provider(client)
    certificate_id = track(client, tmp_path, name="Web server")

    response = set_up(client, certificate_id, provider_id, name="web.example")

    assert response.status_code == 201, response.text
    assert certificate_named(client, "web.example")["id"] == certificate_id


def test_another_certificates_name_is_refused(client, tmp_path, certbot):
    provider_id = create_provider(client)
    certificate_id = track(client, tmp_path)
    track(client, tmp_path, name="taken.example")

    response = set_up(client, certificate_id, provider_id, name="taken.example")

    assert response.status_code == 409
    assert certificate_named(client, "old.example")["managed"] is False


def test_a_renewed_certificate_cannot_be_set_up_again(client, tmp_path, certbot):
    provider_id = create_provider(client)
    certificate_id = track(client, tmp_path)
    set_up(client, certificate_id, provider_id)

    assert set_up(client, certificate_id, provider_id).status_code == 409


def test_an_unknown_certificate_is_not_found(client, certbot):
    provider_id = create_provider(client)

    response = set_up(client, "00000000-0000-4000-8000-000000000000", provider_id)

    assert response.status_code == 404


def test_importing_again_stops_the_wait(client, tmp_path, certbot):
    provider_id = create_provider(client)
    certificate_id = track(client, tmp_path)
    set_up(client, certificate_id, provider_id)

    track(client, tmp_path)

    saved = certificate_named(client, "old.example")
    assert saved["managed"] is False
    assert saved["pending_issue"] is False


def test_changing_the_destination_copies_nothing_yet(client, tmp_path, certbot, deploy_dir):
    provider_id = create_provider(client)
    certificate_id = track(client, tmp_path)
    set_up(client, certificate_id, provider_id)
    target = deploy_dir / "later"

    response = client.put(
        f"/api/certificates/{certificate_id}/destination",
        headers=auth(),
        json={"location": "local", "deploy_path": str(target)},
    )

    assert response.json() == {"status": "saved"}
    assert not target.exists()


def test_hooks_wait_for_the_first_issue(client, tmp_path, certbot, deploy_dir):
    provider_id = create_provider(client)
    certificate_id = track(client, tmp_path)
    set_up(client, certificate_id, provider_id)
    hook = client.post(
        f"/api/certificates/{certificate_id}/hooks",
        headers=auth(),
        json={"name": "Copy", "kind": "copy", "directory": str(deploy_dir / "x")},
    ).json()

    response = client.post(
        f"/api/certificates/{certificate_id}/hooks/{hook['id']}/run", headers=auth()
    )

    assert response.status_code == 409
    assert "has not issued" in response.json()["detail"]


def test_a_remote_certificate_is_watched_where_it_is_until_it_is_issued(
    client, remote, tmp_path, certbot, deploy_dir
):
    provider_id = create_provider(client)
    old = make_certificate(tmp_path / "remote.pem", expires_in_days=50)
    (remote.files / "fullchain.pem").write_bytes(old.read_bytes())
    connection_id = trusted_connection(client, remote)
    imported = client.post(
        "/api/certificates/import",
        headers=auth(),
        json={
            "name": "old.example",
            "location": "remote",
            "remote_connection_id": connection_id,
            "cert_path": "/fullchain.pem",
        },
    )
    assert imported.status_code == 200, imported.text
    certificate_id = certificate_named(client, "old.example")["id"]

    # The new copies go to this machine, so the source is no longer where the destination is.
    response = set_up(client, certificate_id, provider_id, deploy_path=str(deploy_dir / "new"))

    assert response.status_code == 201, response.text
    saved = certificate_named(client, "old.example")
    assert saved["location"] == "local"
    assert saved["source_connection_id"] == connection_id
    assert saved["available"] is True
    assert saved["days_left"] in (49, 50)
    # The source file is still read, so a renewal by the old tool is noticed.
    newer = make_certificate(tmp_path / "remote-new.pem", expires_in_days=80)
    (remote.files / "fullchain.pem").write_bytes(newer.read_bytes())
    check = client.post(f"/api/certificates/{certificate_id}/check", headers=auth())
    assert check.status_code == 200, check.text
    assert certificate_named(client, "old.example")["days_left"] in (79, 80)
    application.refresh_remote_certificates()
    # A connection that holds the source is in use.
    removal = client.delete(f"/api/remote-connections/{connection_id}", headers=auth())
    assert removal.status_code == 409


def test_an_old_database_gains_the_columns(client):
    with db() as connection:
        connection.execute(
            "ALTER TABLE certificates DROP COLUMN pending_issue, DROP COLUMN account_email, "
            "DROP COLUMN source_connection_id"
        )
        connection.execute(
            "INSERT INTO certificates (name, domains, cert_path, created_at) "
            "VALUES ('kept.example', %s, '/missing', '2026-01-01T00:00:00+00:00')",
            (json.dumps([]),),
        )

    application.initialize()

    assert certificate_named(client, "kept.example")["pending_issue"] is False
