import app as application
import paramiko
import pytest
from test_app import auth, make_certificate
from test_remote import trusted_connection


def lineage(base, name, certificate="fullchain.pem", key="privkey.pem"):
    directory = base / name
    directory.mkdir(parents=True)
    make_certificate(directory / certificate)
    if key:
        (directory / key).write_text("private key")
    return directory


def discover(client, **body):
    return client.post("/api/certificates/discover", headers=auth(), json=body)


def names(response):
    return [item["name"] for item in response.json()["certificates"]]


@pytest.fixture
def certbot_tree(tmp_path, monkeypatch):
    """A mounted /etc/letsencrypt: live/<name>/ with certificates, plus unrelated directories."""
    root = tmp_path / "mounted"
    live = root / "live"
    lineage(live, "b.example")
    lineage(live, "a.example", certificate="cert.pem", key=None)
    (live / "empty").mkdir()
    (live / "garbage").mkdir()
    (live / "garbage" / "fullchain.pem").write_text("not a certificate")
    (live / "README").write_text("Certbot's readme")
    monkeypatch.setattr(application, "CERTIFICATES_DIR", root)
    return root


def test_discover_finds_the_certificates_in_a_mounted_certbot_tree(client, certbot_tree):
    for start in ("", str(certbot_tree), str(certbot_tree / "live")):
        response = discover(client, path=start)
        assert response.status_code == 200, response.text
        assert response.json()["path"] == str(certbot_tree / "live")
        assert names(response) == ["a.example", "b.example"]

    first, second = discover(client).json()["certificates"]
    assert first["cert_path"] == str(certbot_tree / "live/a.example/cert.pem")
    assert first["key_path"] is None
    assert second["key_path"] == str(certbot_tree / "live/b.example/privkey.pem")
    assert second["domains"] == ["test.example"]
    assert second["expires_at"]
    assert second["issuer"] == "test.example"


def test_discover_finds_a_certificate_in_the_directory_itself(client, certbot_tree):
    single = lineage(certbot_tree, "single.example")
    response = discover(client, path=str(single))
    assert names(response) == ["single.example"]


def test_discover_stays_inside_the_mounted_directory(client, certbot_tree, tmp_path):
    outside = lineage(tmp_path, "outside.example")
    assert discover(client, path=str(outside)).status_code == 422
    assert discover(client, path=str(certbot_tree / ".." / "outside.example")).status_code == 422

    (certbot_tree / "live" / "link").symlink_to(outside, target_is_directory=True)
    assert "outside.example" not in names(discover(client))
    assert "link" not in names(discover(client))

    secret = tmp_path / "secret.pem"
    make_certificate(secret)
    escaped = certbot_tree / "live" / "escape"
    escaped.mkdir()
    (escaped / "fullchain.pem").symlink_to(secret)
    assert "escape" not in names(discover(client))


def test_discover_reports_an_unreadable_directory(client, certbot_tree):
    assert discover(client, path=str(certbot_tree / "missing")).status_code == 422
    assert discover(client, location="remote").status_code == 422


def test_discover_reads_a_remote_machine_and_starts_at_the_saved_directory(client, remote):
    connection_id = trusted_connection(client, remote)
    lineage(remote.files / "etc/letsencrypt/live", "remote.example")
    lineage(remote.files / "srv/certs", "custom.example")

    default = discover(client, location="remote", remote_connection_id=connection_id)
    assert default.status_code == 200, default.text
    assert default.json()["path"] == "/etc/letsencrypt/live"
    assert names(default) == ["remote.example"]
    assert (
        default.json()["certificates"][0]["cert_path"]
        == "/etc/letsencrypt/live/remote.example/fullchain.pem"
    )

    from_tree = discover(
        client, location="remote", remote_connection_id=connection_id, path="/etc/letsencrypt"
    )
    assert from_tree.json()["path"] == "/etc/letsencrypt/live"

    settings = client.get("/api/settings", headers=auth()).json()
    client.put(
        "/api/settings",
        headers=auth(),
        json={**settings, "remote_certificate_directory": "/srv/certs"},
    )
    saved = discover(client, location="remote", remote_connection_id=connection_id)
    assert names(saved) == ["custom.example"]

    nothing = discover(
        client, location="remote", remote_connection_id=connection_id, path="/etc/ssl"
    )
    assert nothing.status_code == 422
    relative = discover(client, location="remote", remote_connection_id=connection_id, path="etc")
    assert relative.status_code == 422


def test_remote_browsing_opens_at_the_saved_directory_or_the_root(client, remote):
    connection_id = trusted_connection(client, remote)
    (remote.files / "home").mkdir()
    url = f"/api/files/browse?remote_connection_id={connection_id}"

    root = client.get(url, headers=auth())
    assert root.json()["path"] == "/"
    assert [entry["name"] for entry in root.json()["entries"]] == ["home"]

    (remote.files / "etc/letsencrypt/live").mkdir(parents=True)
    saved = client.get(url, headers=auth())
    assert saved.json()["path"] == "/etc/letsencrypt/live"
    assert client.get(url + "&path=/home", headers=auth()).json()["path"] == "/home"
    assert client.get(url + "&path=/missing", headers=auth()).status_code == 422
    assert client.get(url + "&path=relative", headers=auth()).status_code == 422


def test_import_many_tracks_each_certificate_on_its_own(client, certbot_tree):
    found = discover(client).json()["certificates"]
    body = {
        "certificates": [
            {"name": item["name"], "cert_path": item["cert_path"], "key_path": item["key_path"]}
            for item in found
        ]
        + [{"name": "gone.example", "cert_path": str(certbot_tree / "live/gone/fullchain.pem")}]
    }
    response = client.post("/api/certificates/import-many", headers=auth(), json=body)
    assert response.status_code == 200
    assert [(item["name"], item["status"]) for item in response.json()["results"]] == [
        ("a.example", "imported"),
        ("b.example", "imported"),
        ("gone.example", "failed"),
    ]
    assert response.json()["results"][2]["detail"]
    tracked = client.get("/api/certificates", headers=auth()).json()
    assert sorted(item["name"] for item in tracked) == ["a.example", "b.example"]

    assert (
        client.post(
            "/api/certificates/import-many", headers=auth(), json={"certificates": []}
        ).status_code
        == 422
    )


def test_discover_skips_a_remote_file_that_cannot_be_read(client, remote, monkeypatch):
    connection_id = trusted_connection(client, remote)
    lineage(remote.files / "etc/letsencrypt/live", "readable.example")
    lineage(remote.files / "etc/letsencrypt/live", "locked.example")
    original = paramiko.SFTPClient.open

    def open_unless_locked(self, filename, *args, **kwargs):
        if "locked.example" in filename:
            raise OSError("permission denied")
        return original(self, filename, *args, **kwargs)

    monkeypatch.setattr(paramiko.SFTPClient, "open", open_unless_locked)
    response = discover(client, location="remote", remote_connection_id=connection_id)
    assert names(response) == ["readable.example"]


def lineage_issued_by(base, name, issuer):
    directory = base / name
    directory.mkdir(parents=True)
    make_certificate(directory / "fullchain.pem", issuer=issuer)
    return directory


def test_discover_says_which_certificates_come_from_lets_encrypt(client, certbot_tree):
    live = certbot_tree / "live"
    lineage_issued_by(live, "real.example", "Let's Encrypt")
    lineage_issued_by(live, "staging.example", "(STAGING) Let's Encrypt")
    lineage_issued_by(live, "other.example", "Some Other CA")

    flags = {item["name"]: item["letsencrypt"] for item in discover(client).json()["certificates"]}
    assert flags == {
        "a.example": False,
        "b.example": False,
        "other.example": False,
        "real.example": True,
        "staging.example": True,
    }


def test_discover_looks_in_the_folders_below_the_chosen_one(client, certbot_tree):
    nested = certbot_tree / "projects"
    lineage(nested / "site-a", "www.example")
    lineage(nested / "site-b" / "tls", "api.example")
    lineage(nested / "site-b" / "tls" / "old" / "older", "too-deep.example")

    response = discover(client, path=str(nested))
    assert response.status_code == 200, response.text
    assert names(response) == ["www.example", "api.example"]
    assert response.json()["unchecked_directories"] == 0


def test_discover_reports_the_directories_it_did_not_get_to(client, certbot_tree, monkeypatch):
    for number in range(5):
        lineage(certbot_tree / "live", f"extra-{number}.example")
    monkeypatch.setattr(application, "MAX_DISCOVERED_DIRECTORIES", 4)

    response = discover(client)
    # The root and the first three of the nine directories below it were looked at.
    assert names(response) == ["a.example", "b.example"]
    assert response.json()["unchecked_directories"] == 6


def test_discover_stops_at_its_time_limit_with_what_it_has(client, certbot_tree, monkeypatch):
    monkeypatch.setattr(application, "SCAN_TIME_LIMIT", -1)

    response = discover(client)
    assert response.status_code == 200
    assert response.json()["certificates"] == []
    assert response.json()["unchecked_directories"] == 1


def test_discover_checks_a_remote_tree_with_many_folders(client, remote):
    connection_id = trusted_connection(client, remote)
    base = remote.files / "var/etc/acme"
    for number in range(12):
        lineage_issued_by(base, f"site-{number:02d}.example", "Let's Encrypt")
    (base / "site-03.example" / "fullchain.pem").write_text("damaged")
    (base / "notes").mkdir()

    response = discover(
        client, location="remote", remote_connection_id=connection_id, path="/var/etc/acme"
    )
    assert response.status_code == 200, response.text
    assert names(response) == [f"site-{number:02d}.example" for number in range(12) if number != 3]
    assert all(item["letsencrypt"] for item in response.json()["certificates"])
    assert response.json()["unchecked_directories"] == 0


def test_discover_follows_certbot_links_to_the_real_files(client, remote):
    connection_id = trusted_connection(client, remote)
    archive = remote.files / "etc/letsencrypt/archive/linked.example"
    archive.mkdir(parents=True)
    make_certificate(archive / "fullchain1.pem", issuer="Let's Encrypt")
    live = remote.files / "etc/letsencrypt/live/linked.example"
    live.mkdir(parents=True)
    (live / "fullchain.pem").symlink_to(archive / "fullchain1.pem")
    (live / "privkey.pem").symlink_to(archive / "fullchain1.pem")

    response = discover(client, location="remote", remote_connection_id=connection_id)
    assert response.status_code == 200, response.text
    (found,) = response.json()["certificates"]
    assert found["name"] == "linked.example"
    assert found["key_path"].endswith("/privkey.pem")


def test_a_remote_request_that_times_out_is_counted_not_fatal(client, remote, monkeypatch):
    connection_id = trusted_connection(client, remote)
    lineage(remote.files / "etc/letsencrypt/live", "quick.example")
    lineage(remote.files / "etc/letsencrypt/live", "slow.example")
    original = paramiko.SFTPClient.listdir_attr

    def slow_for_one_directory(self, path="."):
        if path.endswith("slow.example"):
            raise TimeoutError("timed out")
        return original(self, path)

    monkeypatch.setattr(paramiko.SFTPClient, "listdir_attr", slow_for_one_directory)
    response = discover(client, location="remote", remote_connection_id=connection_id)
    assert response.status_code == 200, response.text
    assert names(response) == ["quick.example"]
    assert response.json()["unchecked_directories"] == 1


def test_a_certificate_file_that_times_out_is_counted_not_fatal(client, remote, monkeypatch):
    connection_id = trusted_connection(client, remote)
    lineage(remote.files / "etc/letsencrypt/live", "quick.example")
    lineage(remote.files / "etc/letsencrypt/live", "slow.example")
    original = paramiko.SFTPClient.open

    def slow_for_one_file(self, filename, *args, **kwargs):
        if "slow.example" in filename:
            raise TimeoutError("timed out")
        return original(self, filename, *args, **kwargs)

    monkeypatch.setattr(paramiko.SFTPClient, "open", slow_for_one_file)
    response = discover(client, location="remote", remote_connection_id=connection_id)
    assert names(response) == ["quick.example"]
    assert response.json()["unchecked_directories"] == 1


def test_a_remote_timeout_while_browsing_is_reported_as_a_timeout(client, remote, monkeypatch):
    connection_id = trusted_connection(client, remote)
    (remote.files / "fullchain.pem").write_text("certificate")

    def slow(self, *args, **kwargs):
        raise TimeoutError("timed out")

    monkeypatch.setattr(paramiko.SFTPClient, "listdir_attr", slow)
    browse = client.get(
        "/api/files/browse",
        headers=auth(),
        params={"remote_connection_id": connection_id, "path": "/"},
    )
    assert browse.status_code == 502
    assert "timed out" in browse.json()["detail"]

    monkeypatch.undo()
    monkeypatch.setattr(paramiko.SFTPClient, "open", slow)
    inspect = client.post(
        "/api/certificates/inspect",
        headers=auth(),
        json={
            "location": "remote",
            "remote_connection_id": connection_id,
            "cert_path": "/fullchain.pem",
        },
    )
    assert inspect.status_code == 502
    assert "timed out" in inspect.json()["detail"]


def test_a_timeout_in_the_first_place_to_look_is_not_mistaken_for_a_missing_folder(
    client, remote, monkeypatch
):
    connection_id = trusted_connection(client, remote)
    lineage(remote.files / "etc/letsencrypt/live", "remote.example")
    original = paramiko.SFTPClient.listdir_attr

    def slow_for_the_saved_folder(self, path="."):
        if path == "/etc/letsencrypt/live":
            raise TimeoutError("timed out")
        return original(self, path)

    monkeypatch.setattr(paramiko.SFTPClient, "listdir_attr", slow_for_the_saved_folder)
    response = discover(client, location="remote", remote_connection_id=connection_id)
    assert response.status_code == 502
    assert "timed out" in response.json()["detail"]


def opnsense_certificate(base, certificate_id, domain, issuer="Let's Encrypt", key=True):
    """OPNsense's ACME plugin: certs/<id>/ holds the certificate, keys/<id>/ the private key."""
    directory = base / "certs" / certificate_id
    directory.mkdir(parents=True)
    make_certificate(directory / "fullchain.pem", issuer=issuer)
    make_certificate(directory / "cert.pem", issuer=issuer)
    if key:
        (base / "keys" / certificate_id).mkdir(parents=True)
        (base / "keys" / certificate_id / "private.key").write_text("private key")
    return directory


def test_discover_finds_the_key_in_the_keys_folder_beside_certs(client, remote):
    connection_id = trusted_connection(client, remote)
    base = remote.files / "var/etc/acme-client"
    opnsense_certificate(base, "66b3a1f3d9f2a", "one.example")
    opnsense_certificate(base, "66b3a1f3d9f2b", "two.example", key=False)

    response = discover(
        client, location="remote", remote_connection_id=connection_id, path="/var/etc/acme-client"
    )
    assert response.status_code == 200, response.text
    found = {item["cert_path"]: item["key_path"] for item in response.json()["certificates"]}
    assert found == {
        "/var/etc/acme-client/certs/66b3a1f3d9f2a/fullchain.pem": (
            "/var/etc/acme-client/keys/66b3a1f3d9f2a/private.key"
        ),
        "/var/etc/acme-client/certs/66b3a1f3d9f2b/fullchain.pem": None,
    }
    assert response.json()["unchecked_directories"] == 0


def test_discover_finds_the_key_in_the_keys_folder_on_this_machine(client, certbot_tree):
    base = certbot_tree / "acme-client"
    opnsense_certificate(base, "abc123", "local.example")

    response = discover(client, path=str(base))
    (found,) = response.json()["certificates"]
    assert found["key_path"] == str(base / "keys/abc123/private.key")


def test_discover_does_not_look_for_a_key_outside_the_mounted_directory(
    client, certbot_tree, tmp_path
):
    outside = tmp_path / "elsewhere"
    opnsense_certificate(outside, "abc123", "local.example")
    base = certbot_tree / "acme-client"
    base.mkdir()
    (base / "certs").symlink_to(outside / "certs", target_is_directory=True)
    (base / "keys").symlink_to(outside / "keys", target_is_directory=True)

    assert discover(client, path=str(base)).json()["certificates"] == []


def test_discover_names_a_certificate_after_its_domain_when_the_folder_is_an_id(client, remote):
    connection_id = trusted_connection(client, remote)
    base = remote.files / "var/etc/acme-client"
    opnsense_certificate(base, "66b3a1f3d9f2a", "one.example")
    opnsense_certificate(base, "66b3a1f3d9f2b", "two.example")
    lineage(base / "certs", "kept.example")

    response = discover(
        client, location="remote", remote_connection_id=connection_id, path="/var/etc/acme-client"
    )
    # Both ids hold a certificate for test.example, so the second is told apart by its folder.
    # A folder that is already a domain keeps its name.
    assert names(response) == ["test.example", "test.example-66b3a1f3d9f2b", "kept.example"]


def test_import_tracks_a_remote_certificate_with_its_key(client, remote):
    connection_id = trusted_connection(client, remote)
    base = remote.files / "var/etc/acme-client"
    opnsense_certificate(base, "66b3a1f3d9f2a", "one.example")

    imported = client.post(
        "/api/certificates/import",
        headers=auth(),
        json={
            "name": "one.example",
            "location": "remote",
            "remote_connection_id": connection_id,
            "cert_path": "/var/etc/acme-client/certs/66b3a1f3d9f2a/fullchain.pem",
            "key_path": "/var/etc/acme-client/keys/66b3a1f3d9f2a/private.key",
        },
    )
    assert imported.status_code == 200, imported.text
    (tracked,) = client.get("/api/certificates", headers=auth()).json()
    assert tracked["key_path"] == "/var/etc/acme-client/keys/66b3a1f3d9f2a/private.key"
    assert tracked["managed"] is False

    relative = client.post(
        "/api/certificates/import",
        headers=auth(),
        json={
            "name": "two.example",
            "location": "remote",
            "remote_connection_id": connection_id,
            "cert_path": "/var/etc/acme-client/certs/66b3a1f3d9f2a/fullchain.pem",
            "key_path": "keys/private.key",
        },
    )
    assert relative.status_code == 422


def remote_import_body(connection_id, count):
    return {
        "certificates": [
            {
                "name": f"site-{number}.example",
                "location": "remote",
                "remote_connection_id": connection_id,
                "cert_path": f"/certs/site-{number}/fullchain.pem",
                "key_path": f"/keys/site-{number}/private.key",
            }
            for number in range(count)
        ]
    }


def test_import_many_tracks_every_remote_certificate_over_one_login(client, remote):
    connection_id = trusted_connection(client, remote)
    for number in range(7):
        lineage(remote.files / "certs", f"site-{number}")
    before = len(remote.transports)

    response = client.post(
        "/api/certificates/import-many",
        headers=auth(),
        json=remote_import_body(connection_id, 7),
    )
    assert response.status_code == 200, response.text
    assert [item["status"] for item in response.json()["results"]] == ["imported"] * 7
    assert len(client.get("/api/certificates", headers=auth()).json()) == 7
    assert len(remote.transports) - before == 1


def test_import_many_does_not_keep_trying_a_machine_that_cannot_be_reached(
    client, remote, monkeypatch
):
    connection_id = trusted_connection(client, remote)
    attempts = []

    def refuse(self, *args, **kwargs):
        attempts.append(True)
        raise ConnectionRefusedError("connection refused")

    monkeypatch.setattr(paramiko.SSHClient, "connect", refuse)
    response = client.post(
        "/api/certificates/import-many",
        headers=auth(),
        json=remote_import_body(connection_id, 3),
    )
    results = response.json()["results"]
    assert [item["status"] for item in results] == ["failed"] * 3
    assert len({item["detail"] for item in results}) == 1
    assert "connection refused" in results[0]["detail"]
    assert len(attempts) == 1


def test_import_many_answers_in_time_and_says_what_it_left_out(client, certbot_tree, monkeypatch):
    found = discover(client).json()["certificates"]
    monkeypatch.setattr(application, "IMPORT_TIME_LIMIT", -1)

    response = client.post(
        "/api/certificates/import-many",
        headers=auth(),
        json={
            "certificates": [
                {"name": item["name"], "cert_path": item["cert_path"]} for item in found
            ]
        },
    )
    results = response.json()["results"]
    assert [item["status"] for item in results] == ["failed", "failed"]
    assert "took too long" in results[0]["detail"]
    assert client.get("/api/certificates", headers=auth()).json() == []
