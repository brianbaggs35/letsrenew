"""Machines whose SFTP does not work: files are reached with ordinary commands instead."""

import os
import socket
from pathlib import Path

import app as application
import paramiko
import pytest
from app import ShellFiles, ssh_connections
from fastapi import HTTPException
from test_app import auth, make_certificate
from test_remote import save_connection, trust, trusted_connection


def browse(client, connection_id, path):
    return client.get(
        "/api/files/browse",
        headers=auth(),
        params={"remote_connection_id": connection_id, "path": path},
    )


def shell_files(connection_id):
    row = application.load_trusted_connection(connection_id)
    return application.ssh_session(row, reuse=False)


def test_the_test_says_how_a_machine_without_sftp_is_reached(client, shell_only_remote):
    connection_id = save_connection(client, shell_only_remote)
    url = f"/api/remote-connections/{connection_id}/test"
    first = client.post(url, headers=auth(), json={}).json()
    result = client.post(url, headers=auth(), json={"trust_fingerprint": first["fingerprint"]})
    assert result.status_code == 200, result.text
    body = result.json()
    assert body["file_access"] == "commands"
    assert "no working SFTP" in body["message"]
    assert body["message"].endswith("The host key is trusted.")
    assert body["login_seconds"] >= 0


def test_a_slow_login_is_called_out(client, remote, monkeypatch):
    monkeypatch.setattr(application, "SLOW_LOGIN_SECONDS", -1)
    connection_id = save_connection(client, remote)
    url = f"/api/remote-connections/{connection_id}/test"
    first = client.post(url, headers=auth(), json={}).json()
    body = client.post(url, headers=auth(), json={"trust_fingerprint": first["fingerprint"]}).json()
    assert body["file_access"] == "sftp"
    assert "UseDNS" in body["message"]


def test_browsing_a_machine_without_sftp_lists_folders_and_certificates(client, shell_only_remote):
    connection_id = trusted_connection(client, shell_only_remote)
    root = shell_only_remote.files
    (root / "live" / "example.com").mkdir(parents=True)
    (root / "live" / ".hidden").mkdir()
    (root / "live" / "notes.txt").write_text("ignored")
    (root / "live" / "fullchain.pem").write_text("x")

    response = browse(client, connection_id, str(root / "live"))

    assert response.status_code == 200, response.text
    names = [(entry["name"], entry["is_directory"]) for entry in response.json()["entries"]]
    assert names == [(".hidden", True), ("example.com", True), ("fullchain.pem", False)]
    assert response.json()["path"] == os.path.realpath(root / "live")


def test_a_folder_that_is_missing_is_refused_not_timed_out(client, shell_only_remote):
    connection_id = trusted_connection(client, shell_only_remote)
    response = browse(client, connection_id, str(shell_only_remote.files / "missing"))
    assert response.status_code == 422


def test_paths_are_never_run_as_commands(client, shell_only_remote):
    connection_id = trusted_connection(client, shell_only_remote)
    odd = shell_only_remote.files / "x$(touch pwned);`touch pwned`'\"; touch pwned #"
    odd.mkdir()

    response = browse(client, connection_id, str(odd))

    assert response.status_code == 200
    assert response.json()["entries"] == []
    assert not (Path.home() / "pwned").exists()
    assert not (odd / "pwned").exists()


def test_certificates_are_found_and_tracked_without_sftp(client, shell_only_remote, tmp_path):
    connection_id = trusted_connection(client, shell_only_remote)
    site = shell_only_remote.files / "live" / "example.com"
    site.mkdir(parents=True)
    certificate = make_certificate(tmp_path / "found.pem")
    (site / "fullchain.pem").write_bytes(certificate.read_bytes())
    (site / "privkey.pem").write_text("key")

    found = client.post(
        "/api/certificates/discover",
        headers=auth(),
        json={
            "location": "remote",
            "remote_connection_id": connection_id,
            "path": str(shell_only_remote.files / "live"),
        },
    )
    assert found.status_code == 200, found.text
    [item] = found.json()["certificates"]
    assert item["name"] == "example.com"

    tracked = client.post(
        "/api/certificates/import",
        headers=auth(),
        json={
            "name": "example.com",
            "location": "remote",
            "remote_connection_id": connection_id,
            "cert_path": item["cert_path"],
            "key_path": item["key_path"],
        },
    )
    assert tracked.status_code == 200, tracked.text


def test_files_are_copied_without_sftp(client, shell_only_remote, tmp_path):
    connection_id = trusted_connection(client, shell_only_remote)
    cert_path = make_certificate(tmp_path / "fullchain.pem")
    key_path = tmp_path / "privkey.pem"
    key_path.write_text("private")
    target = shell_only_remote.files / "etc" / "certs"

    application.deploy_remote_certificate(connection_id, str(target), cert_path, key_path)

    assert (target / "fullchain.pem").read_bytes() == cert_path.read_bytes()
    assert (target / "privkey.pem").read_text() == "private"
    assert oct((target / "privkey.pem").stat().st_mode & 0o777) == "0o600"
    assert oct((target / "fullchain.pem").stat().st_mode & 0o777) == "0o644"
    assert not [path for path in target.iterdir() if path.name.endswith(".tmp")]


def test_links_are_made_without_sftp(client, shell_only_remote, tmp_path):
    connection_id = trusted_connection(client, shell_only_remote)
    target = shell_only_remote.files / "real"
    target.mkdir()
    (target / "fullchain.pem").write_text("c")
    links = shell_only_remote.files / "links"

    application.link_remote_certificate(connection_id, str(links), str(target), ["fullchain.pem"])

    assert os.readlink(links / "fullchain.pem") == f"{target}/fullchain.pem"
    with pytest.raises(HTTPException) as refused:
        application.link_remote_certificate(connection_id, str(links), str(target), ["gone.pem"])
    assert refused.value.status_code == 422


def test_shell_files_do_the_rest_of_what_sftp_does(client, shell_only_remote):
    connection_id = trusted_connection(client, shell_only_remote)
    root = shell_only_remote.files
    (root / "one").write_text("1")
    with shell_files(connection_id) as client_session:
        files = ShellFiles(client_session)
        files.check()
        assert files.stat(str(root)).st_mode & 0o40000
        assert not files.stat(str(root / "one")).st_mode & 0o40000
        with pytest.raises(FileNotFoundError):
            files.stat(str(root / "none"))
        files.mkdir(str(root / "made"), 0o700)
        assert oct((root / "made").stat().st_mode & 0o777) == "0o700"
        files.chmod(str(root / "one"), 0o640)
        assert oct((root / "one").stat().st_mode & 0o777) == "0o640"
        files.posix_rename(str(root / "one"), str(root / "two"))
        assert (root / "two").exists()
        with files.open(str(root / "two"), "rb") as handle:
            assert handle.read(10) == b"1"
        missing = files.open(str(root / "nothing"), "rb")
        with pytest.raises(FileNotFoundError):
            missing.read()
        files.close()


def test_a_machine_that_runs_nothing_says_so(client, remote, monkeypatch):
    """No SFTP and a login shell that is a menu: both ways fail and the message says so."""
    remote.sftp = False
    connection_id = save_connection(client, remote)
    url = f"/api/remote-connections/{connection_id}/test"
    first = client.post(url, headers=auth(), json={}).json()
    tested = client.post(url, headers=auth(), json={"trust_fingerprint": first["fingerprint"]})
    assert tested.status_code == 502
    assert "SFTP does not work" in tested.json()["detail"]
    response = browse(client, connection_id, "/")
    assert response.status_code == 502
    assert "SFTP does not work" in response.json()["detail"]
    assert "login shell" in response.json()["detail"]


def test_sftp_is_given_up_on_once_per_connection(client, shell_only_remote):
    connection_id = trusted_connection(client, shell_only_remote)
    assert browse(client, connection_id, str(shell_only_remote.files)).status_code == 200
    before = len(shell_only_remote.commands)
    assert browse(client, connection_id, str(shell_only_remote.files)).status_code == 200
    # The second browse went straight to commands: a listing and nothing else.
    assert len(shell_only_remote.commands) - before == 2
    assert len(ssh_connections._sessions) == 1


@pytest.mark.parametrize(
    ("failure", "words"),
    [
        (TimeoutError("timed out"), "timed out"),
        (paramiko.SSHException("Error reading SSH protocol banner"), "timed out"),
        (paramiko.AuthenticationException("Authentication timeout."), "timed out"),
        (paramiko.AuthenticationException("Authentication failed."), "refused the login"),
        (socket.gaierror("unknown name"), "name could not be found"),
        (ConnectionRefusedError("no"), "was refused"),
        (paramiko.SSHException("boom"), "failed: boom"),
    ],
)
def test_failures_say_what_to_check(failure, words):
    assert words in application.ssh_failure("OPNsense", failure)
    assert "OPNsense" in application.ssh_failure("OPNsense", failure)


def test_trust_helper_still_works(client, remote):
    assert trust(client, save_connection(client, remote))["status"] == "untrusted_host_key"
