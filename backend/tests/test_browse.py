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
    assert (
        client.post(
            f"/api/certificates/{managed}/hooks/{hook['id']}/run", headers=auth()
        ).status_code
        == 404
    )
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


def named_certificate(path, common_name, names=(), issuer="Let's Encrypt"):
    """Writes a certificate for `common_name` (and the DNS `names`) and returns its path."""
    from datetime import UTC, datetime, timedelta

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name)])
    builder = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(x509.Name([x509.NameAttribute(NameOID.ORGANIZATION_NAME, issuer)]))
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(datetime.now(UTC) - timedelta(minutes=1))
        .not_valid_after(datetime.now(UTC) + timedelta(days=60))
    )
    if names:
        builder = builder.add_extension(
            x509.SubjectAlternativeName([x509.DNSName(name) for name in names]), critical=False
        )
    certificate = builder.sign(key, hashes.SHA256())
    path.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    return path


def entries_by_name(response):
    assert response.status_code == 200, response.text
    return {entry["name"]: entry for entry in response.json()["entries"]}


def test_local_browsing_describes_certificates_and_the_folders_that_hold_them(
    client, tmp_path, monkeypatch
):
    monkeypatch.setattr(application, "CERTIFICATES_DIR", tmp_path)
    (tmp_path / "67b0e5556d0591.89396230").mkdir()
    named_certificate(
        tmp_path / "67b0e5556d0591.89396230" / "cert.pem",
        "files.example.com",
        ["files.example.com", "www.example.com"],
    )
    (tmp_path / "empty").mkdir()
    named_certificate(tmp_path / "fullchain.pem", "site.example")
    (tmp_path / "broken.pem").write_text("not a certificate")
    (tmp_path / "private.key").write_text("x")

    entries = entries_by_name(browse(client, path=str(tmp_path), describe="true"))

    folder = entries["67b0e5556d0591.89396230"]["details"]
    assert folder["common_name"] == "files.example.com"
    assert folder["domains"] == ["files.example.com", "www.example.com"]
    assert folder["issuer"] == "Let's Encrypt"
    assert folder["expires_at"] > folder["issued_at"]
    # Without a SAN the certificate is still described, by its common name.
    assert entries["fullchain.pem"]["details"]["common_name"] == "site.example"
    assert entries["fullchain.pem"]["details"]["domains"] == ["site.example"]
    for name in ("empty", "broken.pem", "private.key"):
        assert "details" not in entries[name]


def test_certificates_are_only_described_when_asked_for(client, tmp_path, monkeypatch):
    monkeypatch.setattr(application, "CERTIFICATES_DIR", tmp_path)
    named_certificate(tmp_path / "fullchain.pem", "site.example")
    assert "details" not in entries_by_name(browse(client, path=str(tmp_path)))["fullchain.pem"]


def test_folders_that_hold_a_certificate_are_described_when_only_folders_are_listed(
    client, tmp_path, monkeypatch
):
    monkeypatch.setattr(application, "CERTIFICATES_DIR", tmp_path)
    (tmp_path / "67b0e5556d0591.89396230").mkdir()
    named_certificate(tmp_path / "67b0e5556d0591.89396230" / "cert.pem", "files.example.com")
    (tmp_path / "empty").mkdir()
    named_certificate(tmp_path / "fullchain.pem", "site.example")

    entries = entries_by_name(
        browse(client, path=str(tmp_path), describe="true", directories_only="true")
    )

    assert list(entries) == ["67b0e5556d0591.89396230", "empty"]
    assert entries["67b0e5556d0591.89396230"]["details"]["common_name"] == "files.example.com"
    assert "details" not in entries["empty"]


def test_deployment_folders_are_described_too(client, tmp_path, monkeypatch):
    monkeypatch.setattr(application, "DEPLOY_DIR", tmp_path)
    (tmp_path / "deployed").mkdir()
    named_certificate(tmp_path / "deployed" / "fullchain.pem", "site.example")

    entries = entries_by_name(
        browse(
            client,
            path=str(tmp_path),
            describe="true",
            directories_only="true",
            purpose="deployment",
        )
    )

    assert entries["deployed"]["details"]["common_name"] == "site.example"


def test_a_certificate_outside_the_mounted_directory_is_not_read(client, tmp_path, monkeypatch):
    mounted = tmp_path / "mounted"
    mounted.mkdir()
    outside = named_certificate(tmp_path / "outside.pem", "secret.example")
    (mounted / "link.pem").symlink_to(outside)
    (mounted / "dangling.pem").symlink_to(tmp_path / "missing.pem")
    monkeypatch.setattr(application, "CERTIFICATES_DIR", mounted)
    entries = entries_by_name(browse(client, path=str(mounted), describe="true"))
    assert "details" not in entries["link.pem"]
    assert "details" not in entries["dangling.pem"]


def test_remote_browsing_describes_certificates_over_sftp(client, remote, tmp_path):
    (remote.files / "certs" / "6a1f.77").mkdir(parents=True)
    named_certificate(remote.files / "certs" / "6a1f.77" / "fullchain.pem", "nas.example.com")
    (remote.files / "certs" / "plain").mkdir()
    named_certificate(remote.files / "certs" / "chain-only.pem", "ca.example")
    connection_id = trusted_connection(client, remote)

    entries = entries_by_name(
        browse(client, remote_connection_id=connection_id, path="/certs", describe="true")
    )

    assert entries["6a1f.77"]["details"]["common_name"] == "nas.example.com"
    assert entries["chain-only.pem"]["details"]["common_name"] == "ca.example"
    assert "details" not in entries["plain"]
    without = entries_by_name(browse(client, remote_connection_id=connection_id, path="/certs"))
    assert all("details" not in entry for entry in without.values())


def test_remote_folders_are_described_when_only_folders_are_listed(client, remote):
    (remote.files / "certs" / "6a1f.77").mkdir(parents=True)
    named_certificate(remote.files / "certs" / "6a1f.77" / "fullchain.pem", "nas.example.com")
    connection_id = trusted_connection(client, remote)

    entries = entries_by_name(
        browse(
            client,
            remote_connection_id=connection_id,
            path="/certs",
            describe="true",
            directories_only="true",
        )
    )

    assert entries["6a1f.77"]["details"]["common_name"] == "nas.example.com"


def test_remote_browsing_describes_certificates_without_sftp(client, shell_only_remote):
    root = shell_only_remote.files
    (root / "certs" / "6a1f.77").mkdir(parents=True)
    named_certificate(root / "certs" / "6a1f.77" / "cert.pem", "nas.example.com")
    connection_id = trusted_connection(client, shell_only_remote)

    entries = entries_by_name(
        browse(
            client, remote_connection_id=connection_id, path=str(root / "certs"), describe="true"
        )
    )

    assert entries["6a1f.77"]["details"]["common_name"] == "nas.example.com"


def test_a_certificate_without_a_common_name_is_shown_by_its_first_name(tmp_path):
    from datetime import UTC, datetime, timedelta

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([]))
        .issuer_name(x509.Name([]))
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("only.example")]), critical=False)
        .sign(key, hashes.SHA256())
    )
    details = application.describe_certificate_file(
        certificate.public_bytes(serialization.Encoding.PEM)
    )
    assert details["common_name"] == "only.example"
    assert details["issuer"] == ""


def test_describing_stops_at_the_limits_and_skips_unreadable_files(monkeypatch):
    def entry(name, is_directory=False):
        return {"name": name, "path": f"/x/{name}", "is_directory": is_directory}

    reads = []

    def read(path):
        reads.append(path)
        if path.endswith("unreadable.pem"):
            raise PermissionError(path)
        return None

    entries = [entry("unreadable.pem"), entry("a.pem"), entry("b.pem"), entry("notes.txt")]
    monkeypatch.setattr(application, "BROWSE_DESCRIBE_LIMIT", 2)
    application.add_certificate_details(entries, read)
    assert reads == ["/x/unreadable.pem", "/x/a.pem"]

    def time_out(path):
        reads.append(path)
        raise TimeoutError(path)

    reads.clear()
    monkeypatch.setattr(application, "BROWSE_DESCRIBE_LIMIT", 40)
    application.add_certificate_details([entry("a", True), entry("b", True)], time_out)
    assert reads == ["/x/a/fullchain.pem"]

    reads.clear()
    monkeypatch.setattr(application, "BROWSE_DESCRIBE_SECONDS", -1)
    application.add_certificate_details(entries, read)
    assert reads == []
