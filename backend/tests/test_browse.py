import app as application
import pytest
from app import db
from test_app import auth, make_certificate
from test_remote import trusted_connection


def browse(client, **params):
    return client.get("/api/files/browse", headers=auth(), params=params)


@pytest.mark.parametrize("purpose", ["certificate", "deployment"])
def test_browsing_needs_the_directory_to_be_mounted(client, tmp_path, monkeypatch, purpose):
    monkeypatch.setattr(application, "CERTIFICATES_DIR", tmp_path / "none")
    monkeypatch.setattr(application, "DEPLOY_DIR", tmp_path / "none")
    response = browse(client, purpose=purpose)
    assert response.status_code == 422
    assert "unavailable" in response.json()["detail"]
    assert ("deployment" in response.json()["detail"]) == (purpose == "deployment")


def test_browsing_a_file_is_refused(client, tmp_path, monkeypatch):
    (tmp_path / "fullchain.pem").write_text("x")
    monkeypatch.setattr(application, "CERTIFICATES_DIR", tmp_path)
    assert browse(client, path=str(tmp_path / "fullchain.pem")).status_code == 422


def test_remote_browsing_can_list_directories_only(client, remote):
    (remote.files / "etc").mkdir()
    (remote.files / "fullchain.pem").write_text("x")
    (remote.files / "notes.txt").write_text("x")
    connection_id = trusted_connection(client, remote)
    both = browse(client, remote_connection_id=connection_id, path="/")
    assert [entry["name"] for entry in both.json()["entries"]] == ["etc", "fullchain.pem"]
    only = browse(client, remote_connection_id=connection_id, path="/", directories_only="true")
    assert [entry["name"] for entry in only.json()["entries"]] == ["etc"]


def test_inspecting_reports_unreadable_certificates(client, tmp_path, monkeypatch, remote):
    monkeypatch.setattr(application, "CERTIFICATES_DIR", tmp_path)
    (tmp_path / "bad.pem").write_text("not a certificate")
    inspect = "/api/certificates/inspect"
    bad = client.post(inspect, headers=auth(), json={"cert_path": str(tmp_path / "bad.pem")})
    assert bad.status_code == 422
    (tmp_path / "directory.pem").mkdir()
    unreadable = client.post(
        inspect, headers=auth(), json={"cert_path": str(tmp_path / "directory.pem")}
    )
    assert unreadable.status_code == 422
    no_connection = client.post(
        inspect, headers=auth(), json={"cert_path": "/x", "location": "remote"}
    )
    assert no_connection.status_code == 422
    connection_id = trusted_connection(client, remote)
    relative = client.post(
        inspect,
        headers=auth(),
        json={"cert_path": "x.pem", "location": "remote", "remote_connection_id": connection_id},
    )
    assert relative.status_code == 422


def test_hooks_stop_when_the_certificate_is_no_longer_managed(
    client, managed, tmp_path, monkeypatch
):
    monkeypatch.setattr(application, "DEPLOY_DIR", tmp_path)
    hook = client.post(
        f"/api/certificates/{managed}/hooks",
        headers=auth(),
        json={"name": "Copy", "kind": "copy", "directory": str(tmp_path / "x")},
    ).json()
    monkeypatch.setattr(application, "CERTIFICATES_DIR", tmp_path)
    certificate = make_certificate(tmp_path / "tracked.pem")
    imported = client.post(
        "/api/certificates/import",
        headers=auth(),
        json={"name": "managed.example", "cert_path": str(certificate)},
    )
    assert imported.status_code == 200
    assert client.post(f"/api/hooks/{hook['id']}/run", headers=auth()).status_code == 404
    assert client.get(f"/api/certificates/{managed}/hooks", headers=auth()).status_code == 404
    with db() as connection:
        assert connection.execute("SELECT COUNT(*) AS n FROM deploy_hooks").fetchone()["n"] == 1


def test_a_directory_that_cannot_be_listed_is_reported(client, tmp_path, monkeypatch):
    monkeypatch.setattr(application, "CERTIFICATES_DIR", tmp_path)

    def refuse(self):
        raise PermissionError("no access")

    monkeypatch.setattr(application.Path, "iterdir", refuse)
    response = browse(client, path=str(tmp_path))
    assert response.status_code == 422
    assert response.json()["detail"] == "The selected directory is not readable"


def test_only_certificate_and_key_files_are_listed_with_the_folders(client, tmp_path, monkeypatch):
    monkeypatch.setattr(application, "CERTIFICATES_DIR", tmp_path)
    (tmp_path / "site").mkdir()
    for name in ("a.pem", "b.CRT", "c.cer", "d.key", "notes.txt", "e"):
        (tmp_path / name).write_text("x")
    response = browse(client, path=str(tmp_path))
    assert [entry["name"] for entry in response.json()["entries"]] == [
        "site",
        "a.pem",
        "b.CRT",
        "c.cer",
        "d.key",
    ]
