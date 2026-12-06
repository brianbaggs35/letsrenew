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
