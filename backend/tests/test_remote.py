import io
import socket
import stat
import subprocess

import app as application
import paramiko
import pytest
import ssh_stub
from app import db
from ssh_stub import PASSWORD, USERNAME
from test_app import MISSING_ID, auth, create_provider, insert_certificate, make_certificate


def save_connection(client, machine, **overrides):
    payload = {
        "name": "web-1",
        "host": "127.0.0.1",
        "port": machine.port,
        "username": USERNAME,
        "auth_method": "password",
        "password": PASSWORD,
    }
    response = client.post("/api/remote-connections", headers=auth(), json={**payload, **overrides})
    assert response.status_code == 200, response.text
    return response.json()["id"]


def trust(client, connection_id):
    first = client.post(f"/api/remote-connections/{connection_id}/test", headers=auth(), json={})
    assert first.json()["status"] == "untrusted_host_key"
    second = client.post(
        f"/api/remote-connections/{connection_id}/test",
        headers=auth(),
        json={"trust_fingerprint": first.json()["fingerprint"]},
    )
    assert second.json()["status"] == "ok"
    return first.json()


def trusted_connection(client, remote, **overrides):
    connection_id = save_connection(client, remote, **overrides)
    trust(client, connection_id)
    return connection_id


def test_inspect_remote_certificate_returns_domains_for_adoption(client, remote, tmp_path):
    certificate_path = make_certificate(tmp_path / "remote-fullchain.pem")
    (remote.files / "fullchain.pem").write_bytes(certificate_path.read_bytes())
    connection_id = trusted_connection(client, remote)

    response = client.post(
        "/api/certificates/inspect",
        headers=auth(),
        json={
            "location": "remote",
            "remote_connection_id": connection_id,
            "cert_path": "/fullchain.pem",
        },
    )
    assert response.status_code == 200
    assert response.json()["name"] == "test.example"
    assert response.json()["domains"] == ["test.example"]


def test_remote_file_browse_lists_directories_and_certificate_files(client, remote):
    (remote.files / "live").mkdir()
    (remote.files / "fullchain.pem").write_text("certificate")
    (remote.files / "notes.txt").write_text("not a certificate")
    connection_id = trusted_connection(client, remote)

    response = client.get(
        "/api/files/browse",
        headers=auth(),
        params={"remote_connection_id": connection_id, "path": "/", "directories_only": "false"},
    )
    assert response.status_code == 200
    entries = response.json()["entries"]
    assert entries == [
        {"name": "live", "path": "/live", "is_directory": True},
        {"name": "fullchain.pem", "path": "/fullchain.pem", "is_directory": False},
    ]


def private_key_text(key, passphrase=None):
    buffer = io.StringIO()
    key.write_private_key(buffer, password=passphrase)
    return buffer.getvalue()


def test_a_new_host_key_must_be_confirmed_before_anything_is_sent(client, remote):
    connection_id = save_connection(client, remote)
    url = f"/api/remote-connections/{connection_id}/test"

    first = client.post(url, headers=auth(), json={}).json()
    assert first["status"] == "untrusted_host_key"
    assert first["key_type"] == "ecdsa-sha2-nistp256"
    assert first["fingerprint"].startswith("SHA256:")
    fingerprint = client.get("/api/remote-connections", headers=auth()).json()[0][
        "host_key_fingerprint"
    ]
    assert fingerprint is None

    wrong = client.post(url, headers=auth(), json={"trust_fingerprint": "SHA256:nope"}).json()
    assert wrong["status"] == "untrusted_host_key"

    confirmed = client.post(url, headers=auth(), json={"trust_fingerprint": first["fingerprint"]})
    assert confirmed.json()["status"] == "ok"
    assert confirmed.json()["file_access"] == "sftp"
    summary = client.get("/api/remote-connections", headers=auth()).json()[0]
    assert summary["host_key_fingerprint"] == first["fingerprint"]
    assert summary["host_key_type"] == "ecdsa-sha2-nistp256"
    again = client.post(url, headers=auth(), json={}).json()
    assert again["status"] == "ok"


def test_key_authentication_with_a_pasted_key_a_passphrase_and_a_key_file(
    client, remote, key_folder
):
    client_key = remote.authorized_key
    trusted_connection(
        client, remote, name="pasted", auth_method="key", private_key=private_key_text(client_key)
    )
    trusted_connection(
        client,
        remote,
        name="phrase",
        auth_method="key",
        private_key=private_key_text(client_key, "open sesame"),
        passphrase="open sesame",
    )
    key_file = key_folder / "id_ecdsa"
    key_file.write_text(private_key_text(client_key))
    trusted_connection(client, remote, name="file", auth_method="key", key_path=str(key_file))

    wrong = save_connection(
        client,
        remote,
        name="wrong",
        auth_method="key",
        private_key=private_key_text(client_key, "open sesame"),
        passphrase="nope",
    )
    response = client.post(f"/api/remote-connections/{wrong}/test", headers=auth(), json={})
    refused = client.post(
        f"/api/remote-connections/{wrong}/test",
        headers=auth(),
        json={"trust_fingerprint": response.json()["fingerprint"]},
    )
    assert refused.status_code == 502

    stranger = save_connection(
        client,
        remote,
        name="stranger",
        auth_method="key",
        private_key=private_key_text(paramiko.ECDSAKey.generate()),
    )
    response = client.post(f"/api/remote-connections/{stranger}/test", headers=auth(), json={})
    refused = client.post(
        f"/api/remote-connections/{stranger}/test",
        headers=auth(),
        json={"trust_fingerprint": response.json()["fingerprint"]},
    )
    assert refused.status_code == 502


def test_a_wrong_login_an_unreachable_host_and_a_changed_host_key_are_refused(client, remote):
    wrong_password = save_connection(client, remote, name="wrong", password="not the password")
    response = client.post(
        f"/api/remote-connections/{wrong_password}/test", headers=auth(), json={}
    )
    fingerprint = response.json()["fingerprint"]
    refused = client.post(
        f"/api/remote-connections/{wrong_password}/test",
        headers=auth(),
        json={"trust_fingerprint": fingerprint},
    )
    assert refused.status_code == 502
    assert "wrong refused the login" in refused.json()["detail"]

    connection_id = trusted_connection(client, remote)
    other = paramiko.ECDSAKey.generate()
    with db() as connection:
        connection.execute(
            "UPDATE remote_connections SET host_key = %s WHERE id = %s",
            (f"{other.get_name()} {other.get_base64()}", connection_id),
        )
    changed = client.post(f"/api/remote-connections/{connection_id}/test", headers=auth(), json={})
    assert changed.status_code == 502

    with socket.socket() as spare:
        spare.bind(("127.0.0.1", 0))
        closed_port = spare.getsockname()[1]
    unreachable = save_connection(client, remote, name="gone", port=closed_port)
    response = client.post(f"/api/remote-connections/{unreachable}/test", headers=auth(), json={})
    assert response.status_code == 502
    assert "Could not reach 127.0.0.1" in response.json()["detail"]


def test_remote_connection_test_and_host_key_routes_report_missing_connections(client):
    tested = client.post("/api/remote-connections/9/test", headers=auth(), json={})
    forgotten = client.delete("/api/remote-connections/9/host-key", headers=auth())
    assert [tested.status_code, forgotten.status_code] == [404, 404]


def test_changing_the_address_or_forgetting_the_key_removes_the_pinned_host_key(client, remote):
    connection_id = trusted_connection(client, remote)
    base = {
        "name": "web-1",
        "host": "127.0.0.1",
        "port": remote.port,
        "username": USERNAME,
        "auth_method": "password",
    }
    renamed = client.put(
        f"/api/remote-connections/{connection_id}",
        headers=auth(),
        json={**base, "name": "web-one"},
    )
    assert renamed.status_code == 200
    listed = client.get("/api/remote-connections", headers=auth()).json()[0]
    assert listed["name"] == "web-one"
    assert listed["host_key_fingerprint"]

    moved = client.put(
        f"/api/remote-connections/{connection_id}",
        headers=auth(),
        json={**base, "host": "localhost"},
    )
    assert moved.status_code == 200
    fingerprint = client.get("/api/remote-connections", headers=auth()).json()[0][
        "host_key_fingerprint"
    ]
    assert fingerprint is None

    trust_back = client.put(
        f"/api/remote-connections/{connection_id}",
        headers=auth(),
        json={**base, "host": "127.0.0.1"},
    )
    assert trust_back.status_code == 200
    trust(client, connection_id)
    forgotten = client.delete(f"/api/remote-connections/{connection_id}/host-key", headers=auth())
    assert forgotten.json() == {"status": "forgotten"}
    fingerprint = client.get("/api/remote-connections", headers=auth()).json()[0][
        "host_key_fingerprint"
    ]
    assert fingerprint is None


def test_a_connection_without_a_trusted_key_cannot_be_used(client, remote, tmp_path):
    connection_id = save_connection(client, remote)
    cert = make_certificate(tmp_path / "cert.pem")
    key = tmp_path / "key.pem"
    key.write_text("key")
    with pytest.raises(application.HTTPException) as caught:
        application.deploy_remote_certificate(connection_id, "/certs", cert, key)
    assert caught.value.status_code == 409
    row = application.load_remote_connection(connection_id)
    with pytest.raises(application.HTTPException, match="has not been trusted"):
        with application.ssh_session(row):
            pass


def test_deploy_remote_certificate_writes_files_with_secure_modes(client, remote, tmp_path):
    connection_id = trusted_connection(client, remote)
    cert = make_certificate(tmp_path / "cert.pem")
    key = tmp_path / "key.pem"
    key.write_text("private key")

    application.deploy_remote_certificate(connection_id, "/etc/ssl/site", cert, key)
    target = remote.files / "etc" / "ssl" / "site"
    assert (target / "fullchain.pem").read_bytes() == cert.read_bytes()
    assert (target / "privkey.pem").read_text() == "private key"
    assert stat.S_IMODE((target / "fullchain.pem").stat().st_mode) == 0o644
    assert stat.S_IMODE((target / "privkey.pem").stat().st_mode) == 0o600

    key.write_text("renewed key")
    application.deploy_remote_certificate(connection_id, "/etc/ssl/site/", cert, key)
    assert (target / "privkey.pem").read_text() == "renewed key"
    assert sorted(path.name for path in target.iterdir()) == ["fullchain.pem", "privkey.pem"]

    with pytest.raises(application.HTTPException, match="Certificate file is missing"):
        application.deploy_remote_certificate(connection_id, "/x", tmp_path / "none.pem", key)


@pytest.fixture
def protected_folder(monkeypatch):
    """Makes the machine refuse to write or link inside /protected, as a root-owned folder does."""

    def refuse(method):
        def guarded(self, *args):
            if any(isinstance(value, str) and value.startswith("/protected") for value in args):
                return paramiko.SFTP_PERMISSION_DENIED
            return method(self, *args)

        return guarded

    for name in ("open", "mkdir", "symlink"):
        monkeypatch.setattr(ssh_stub.StubSFTP, name, refuse(getattr(ssh_stub.StubSFTP, name)))


def test_a_refused_write_is_not_reported_as_a_failed_connection(
    client, remote, protected_folder, tmp_path
):
    (remote.files / "protected").mkdir()
    connection_id = trusted_connection(client, remote)
    cert = make_certificate(tmp_path / "cert.pem")
    key = tmp_path / "key.pem"
    key.write_text("private key")

    with pytest.raises(application.HTTPException) as caught:
        application.deploy_remote_certificate(connection_id, "/protected/site", cert, key)

    detail = caught.value.detail
    assert caught.value.status_code == 502
    assert detail.startswith(f"Logged in to web-1 as {USERNAME}, but web-1 would not let")
    assert "/protected/site" in detail
    assert "permission denied" in detail
    assert "SSH connection to" not in detail
    assert "OPNsense" in detail
    assert list((remote.files / "protected").iterdir()) == []


def test_a_refused_link_is_not_reported_as_a_failed_connection(
    client, remote, protected_folder, tmp_path
):
    (remote.files / "protected").mkdir()
    (remote.files / "live").mkdir()
    (remote.files / "live" / "fullchain.pem").write_text("certificate")
    connection_id = trusted_connection(client, remote)

    with pytest.raises(application.HTTPException) as caught:
        application.link_remote_certificate(
            connection_id, "/protected/links", "/live", ["fullchain.pem"]
        )

    assert caught.value.status_code == 502
    assert caught.value.detail.startswith(f"Logged in to web-1 as {USERNAME}")
    assert "/protected/links" in caught.value.detail


def test_a_refused_write_keeps_the_connection_for_the_next_try(
    client, remote, protected_folder, tmp_path
):
    (remote.files / "protected").mkdir()
    connection_id = trusted_connection(client, remote)
    cert = make_certificate(tmp_path / "cert.pem")
    key = tmp_path / "key.pem"
    key.write_text("private key")

    with pytest.raises(application.HTTPException):
        application.deploy_remote_certificate(connection_id, "/protected/site", cert, key)
    application.deploy_remote_certificate(connection_id, "/open/site", cert, key)

    assert (remote.files / "open" / "site" / "fullchain.pem").is_file()


def test_issuing_a_remote_certificate_copies_it_over_sftp(client, remote, monkeypatch, tmp_path):
    provider_id = create_provider(client)
    connection_id = trusted_connection(client, remote)
    monkeypatch.setattr(application, "ensure_plugin", lambda package: None)
    monkeypatch.setattr(application, "LE_DIR", tmp_path / "letsencrypt")

    def fake_certbot(command, **kwargs):
        live = application.LE_DIR / "live" / "remote.example"
        live.mkdir(parents=True, exist_ok=True)
        make_certificate(live / "fullchain.pem")
        (live / "privkey.pem").write_text("issued key")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(application.subprocess, "run", fake_certbot)
    request = {
        "name": "remote.example",
        "domains": ["remote.example"],
        "email": "admin@example.test",
        "provider_id": provider_id,
        "location": "remote",
        "remote_connection_id": connection_id,
        "remote_deploy_path": "/srv/tls",
    }

    for broken, expected in (
        ({"serve_app": True}, 422),
        ({"deploy_path": "/var/ssl-copy"}, 422),
        ({"remote_connection_id": None}, 422),
        ({"remote_deploy_path": None}, 422),
        ({"remote_deploy_path": "relative"}, 422),
        ({"remote_connection_id": 999}, 404),
    ):
        response = client.post(
            "/api/certificates/issue", headers=auth(), json={**request, **broken}
        )
        assert response.status_code == expected, (broken, response.text)

    response = client.post("/api/certificates/issue", headers=auth(), json=request)
    assert response.status_code == 202
    assert (remote.files / "srv" / "tls" / "privkey.pem").read_text() == "issued key"

    [listed] = client.get("/api/certificates", headers=auth()).json()
    assert listed["location"] == "remote"
    assert listed["managed"] is True
    assert listed["remote_connection_name"] == "web-1"
    assert listed["remote_deploy_path"] == "/srv/tls"
    assert listed["issuer"] == "test.example"
    assert listed["issued_at"]
    assert listed["available"] is True

    (remote.files / "srv" / "tls" / "privkey.pem").unlink()
    monkeypatch.setattr(
        application,
        "run_renewal",
        lambda row, force: subprocess.CompletedProcess([], 0, "", ""),
    )
    renewed = client.post(f"/api/certificates/{listed['id']}/renew", headers=auth())
    assert renewed.status_code == 200
    assert (remote.files / "srv" / "tls" / "privkey.pem").read_text() == "issued key"

    in_use = client.delete(f"/api/remote-connections/{connection_id}", headers=auth())
    assert in_use.status_code == 409
    client.delete(f"/api/certificates/{listed['id']}", headers=auth())
    removed = client.delete(f"/api/remote-connections/{connection_id}", headers=auth())
    assert removed.status_code == 200


def test_an_untrusted_connection_stops_a_remote_issue_before_certbot_runs(
    client, remote, monkeypatch
):
    provider_id = create_provider(client)
    connection_id = save_connection(client, remote)
    monkeypatch.setattr(
        application.subprocess, "run", lambda *args, **kwargs: pytest.fail("certbot ran")
    )
    response = client.post(
        "/api/certificates/issue",
        headers=auth(),
        json={
            "name": "remote.example",
            "domains": ["remote.example"],
            "email": "admin@example.test",
            "provider_id": provider_id,
            "location": "remote",
            "remote_connection_id": connection_id,
            "remote_deploy_path": "/srv/tls",
        },
    )
    assert response.status_code == 409


def test_a_remote_certificate_can_be_imported_and_checked_again(client, remote):
    connection_id = trusted_connection(client, remote)
    (remote.files / "etc").mkdir()
    make_certificate(remote.files / "etc" / "site.pem", expires_in_days=60)
    payload = {
        "name": "far-away",
        "location": "remote",
        "cert_path": "/etc/site.pem",
        "remote_connection_id": connection_id,
    }

    imported = client.post("/api/certificates/import", headers=auth(), json=payload)
    assert imported.json() == {"status": "imported"}
    [listed] = client.get("/api/certificates", headers=auth()).json()
    assert listed["location"] == "remote"
    assert listed["managed"] is False
    assert listed["cert_path"] == "/etc/site.pem"
    assert listed["remote_connection_name"] == "web-1"
    assert listed["days_left"] in (59, 60)
    assert listed["available"] is True
    assert listed["issued_at"]

    make_certificate(remote.files / "etc" / "site.pem", expires_in_days=10)
    checked = client.post(f"/api/certificates/{listed['id']}/check", headers=auth())
    assert checked.json() == {"status": "checked"}
    [refreshed] = client.get("/api/certificates", headers=auth()).json()
    assert refreshed["days_left"] in (9, 10)

    again = client.post("/api/certificates/import", headers=auth(), json=payload)
    assert again.status_code == 200
    listed_again = client.get("/api/certificates", headers=auth()).json()
    assert len(listed_again) == 1


def test_remote_import_and_check_report_problems(client, remote):
    connection_id = trusted_connection(client, remote)
    (remote.files / "bad.pem").write_text("not a certificate")
    base = {"name": "far-away", "location": "remote", "remote_connection_id": connection_id}

    def post_import(**changes):
        return client.post(
            "/api/certificates/import",
            headers=auth(),
            json={**base, "cert_path": "/bad.pem", **changes},
        )

    assert post_import().status_code == 422
    assert post_import(cert_path="/missing.pem").status_code == 422
    assert post_import(cert_path="relative.pem").status_code == 422
    assert post_import(remote_connection_id=None).status_code == 422
    assert post_import(remote_connection_id=404).status_code == 404

    missing = client.post(f"/api/certificates/{MISSING_ID}/check", headers=auth())
    assert missing.status_code == 404
    local_id = insert_certificate("local.example", provider_id=None)
    local_check = client.post(f"/api/certificates/{local_id}/check", headers=auth())
    assert local_check.status_code == 409


def test_renewal_loop_rechecks_remote_certificates_and_logs_failures(
    client, remote, monkeypatch, capsys
):
    connection_id = trusted_connection(client, remote)
    make_certificate(remote.files / "site.pem", expires_in_days=40)
    client.post(
        "/api/certificates/import",
        headers=auth(),
        json={
            "name": "far-away",
            "location": "remote",
            "cert_path": "/site.pem",
            "remote_connection_id": connection_id,
        },
    )
    make_certificate(remote.files / "site.pem", expires_in_days=20)
    application.renew_due_certificates()
    days_left = client.get("/api/certificates", headers=auth()).json()[0]["days_left"]
    assert days_left in (19, 20)

    (remote.files / "site.pem").unlink()
    application.renew_due_certificates()
    assert "Could not check far-away on its remote machine" in capsys.readouterr().out
    days_left = client.get("/api/certificates", headers=auth()).json()[0]["days_left"]
    assert days_left in (19, 20)


def test_a_remote_certificate_without_readable_info_is_unavailable():
    row = {
        "cert_path": "/x.pem",
        "managed": False,
        "location": "remote",
        "remote_info": None,
        "deploy_path": None,
        "domains": "[]",
    }
    details = application.certificate_details(row)
    assert details["available"] is False
    assert details["expires_at"] is None
    assert details["remote_connection_id"] is None


def test_databases_from_before_remote_certificates_are_upgraded():
    with db() as connection:
        connection.execute(
            "ALTER TABLE certificates DROP COLUMN location, DROP COLUMN remote_connection_id, "
            "DROP COLUMN remote_deploy_path, DROP COLUMN remote_info"
        )
        connection.execute("ALTER TABLE remote_connections DROP COLUMN host_key")
    application.initialize()
    with db() as connection:
        columns = {
            row["column_name"]
            for row in connection.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name IN ('certificates', 'remote_connections')"
            ).fetchall()
        }
    assert {"location", "remote_connection_id", "remote_deploy_path", "remote_info"} <= columns
    assert "host_key" in columns
