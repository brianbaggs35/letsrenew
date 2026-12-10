from pathlib import Path

import app as application
import paramiko
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519
from test_app import auth
from test_remote import private_key_text, save_connection, trust, trusted_connection


def key_text(passphrase=None):
    return private_key_text(paramiko.ECDSAKey.generate(), passphrase)


def key_connection(client, remote, path, **overrides):
    return client.post(
        "/api/remote-connections",
        headers=auth(),
        json={
            "name": "keyed",
            "host": "127.0.0.1",
            "port": remote.port,
            "username": "deploy",
            "auth_method": "key",
            "key_path": str(path),
            **overrides,
        },
    )


def test_the_key_folder_offers_the_private_keys_in_it(client, key_folder, tmp_path):
    (key_folder / "id_ed25519").write_text(key_text())
    (key_folder / "id_ed25519.pub").write_text("ssh-ed25519 AAAA public")
    (key_folder / "notes.txt").write_text("not a key")
    (key_folder / "known_hosts").write_text("host ssh-rsa AAAA")
    nested = key_folder / "team" / "web"
    nested.mkdir(parents=True)
    (nested / "id_rsa").write_text(key_text())
    deep = key_folder / "a" / "b" / "c"
    deep.mkdir(parents=True)
    (deep / "too_deep").write_text(key_text())
    (key_folder / "a" / "b" / "deepest_scanned").write_text(key_text())
    outside = tmp_path / "elsewhere"
    outside.write_text(key_text())
    (key_folder / "escape").symlink_to(outside)
    (key_folder / "alias").symlink_to(key_folder / "id_ed25519")

    response = client.get("/api/ssh-keys", headers=auth())

    assert response.status_code == 200
    assert response.json() == {
        "directory": str(key_folder),
        "files": [
            str(key_folder / "alias"),
            str(key_folder / "id_ed25519"),
            str(key_folder / "a" / "b" / "deepest_scanned"),
            str(key_folder / "team" / "web" / "id_rsa"),
        ],
        "encrypted": [],
    }


def test_an_unmounted_key_folder_offers_nothing(client, tmp_path, monkeypatch):
    monkeypatch.setattr(application, "SSH_KEYS_DIR", tmp_path / "not-mounted")
    assert client.get("/api/ssh-keys", headers=auth()).json()["files"] == []


def test_a_key_file_that_cannot_be_opened_is_not_offered(client, key_folder, monkeypatch):
    (key_folder / "id_ed25519").write_text(key_text())
    monkeypatch.setattr(
        application.Path, "open", lambda *args, **kwargs: (_ for _ in ()).throw(OSError())
    )
    assert client.get("/api/ssh-keys", headers=auth()).json()["files"] == []


def test_the_key_folder_listing_needs_a_session(client):
    assert client.get("/api/ssh-keys").status_code == 401


def test_a_connection_can_use_a_key_file_from_the_key_folder(client, remote, key_folder):
    key_file = key_folder / "id_ecdsa"
    key_file.write_text(private_key_text(remote.authorized_key))

    response = key_connection(client, remote, key_file)

    assert response.status_code == 200, response.text
    trust(client, response.json()["id"])
    [saved] = client.get("/api/remote-connections", headers=auth()).json()
    assert saved["key_path"] == str(key_file)
    assert saved["has_private_key"] is False


@pytest.mark.parametrize("where", ["outside", "traversal", "link"])
def test_a_key_file_outside_the_key_folder_is_refused(client, remote, key_folder, tmp_path, where):
    stray = tmp_path / "stray_key"
    stray.write_text(key_text())
    (key_folder / "link").symlink_to(stray)
    path = {
        "outside": stray,
        "traversal": key_folder / ".." / "stray_key",
        "link": key_folder / "link",
    }[where]

    response = key_connection(client, remote, path)

    assert response.status_code == 422
    assert "must be inside the mounted key folder" in response.json()["detail"]
    assert "SSH_KEYS_HOST_PATH" in response.json()["detail"]
    assert client.get("/api/remote-connections", headers=auth()).json() == []


def test_a_key_file_that_does_not_exist_is_refused(client, remote, key_folder):
    response = key_connection(client, remote, key_folder / "missing")
    assert response.status_code == 422
    assert response.json()["detail"].startswith(f"There is no key file at {key_folder}/missing")


def test_a_file_that_is_not_a_key_is_refused(client, remote, key_folder):
    (key_folder / "notes").write_text("just some notes")
    response = key_connection(client, remote, key_folder / "notes")
    assert response.status_code == 422
    assert "could not be read as a private key" in response.json()["detail"]


def test_a_key_file_with_a_passphrase_needs_it(client, remote, key_folder):
    key_file = key_folder / "locked"
    key_file.write_text(key_text("open sesame"))

    missing = key_connection(client, remote, key_file)
    wrong = key_connection(client, remote, key_file, passphrase="nope")
    right = key_connection(client, remote, key_file, passphrase="open sesame")

    assert missing.status_code == 422
    assert "protected by a passphrase" in missing.json()["detail"]
    assert wrong.status_code == 422
    assert "could not be read as a private key" in wrong.json()["detail"]
    assert right.status_code == 200


def test_a_pasted_key_wins_over_a_key_file_that_is_not_checked(client, remote, key_folder):
    response = key_connection(
        client, remote, "/somewhere/else", private_key=private_key_text(remote.authorized_key)
    )
    assert response.status_code == 200


def test_a_key_file_that_leaves_the_key_folder_stops_the_connection(
    client, remote, key_folder, tmp_path, monkeypatch
):
    key_file = key_folder / "id_ecdsa"
    key_file.write_text(private_key_text(remote.authorized_key))
    connection_id = key_connection(client, remote, key_file).json()["id"]
    trust(client, connection_id)
    monkeypatch.setattr(application, "SSH_KEYS_DIR", tmp_path / "another-folder")

    response = client.post(f"/api/remote-connections/{connection_id}/test", headers=auth(), json={})

    assert response.status_code == 422
    assert "must be inside the mounted key folder" in response.json()["detail"]


def test_the_other_ways_to_sign_in_are_unaffected(client, remote):
    trusted_connection(client, remote)
    save_connection(client, remote, name="pasted", auth_method="key", private_key=key_text())


def written_key(tmp_path, name, fmt, passphrase=None):
    """A real Ed25519 private key file in one of the formats keys come in."""
    encryption = (
        serialization.BestAvailableEncryption(passphrase)
        if passphrase
        else serialization.NoEncryption()
    )
    key = ed25519.Ed25519PrivateKey.generate()
    path = tmp_path / name
    path.write_bytes(key.private_bytes(serialization.Encoding.PEM, fmt, encryption))
    return path


@pytest.mark.parametrize(
    ("fmt", "passphrase", "encrypted"),
    [
        (serialization.PrivateFormat.OpenSSH, None, False),
        (serialization.PrivateFormat.OpenSSH, b"secret", True),
        (serialization.PrivateFormat.PKCS8, None, False),
        (serialization.PrivateFormat.PKCS8, b"secret", True),
    ],
)
def test_a_key_that_needs_a_passphrase_is_recognised(tmp_path, fmt, passphrase, encrypted):
    path = written_key(tmp_path, "key", fmt, passphrase)
    assert application.key_is_encrypted(path) is encrypted


def test_an_old_pem_key_with_a_passphrase_is_recognised(tmp_path):
    plain = tmp_path / "plain"
    plain.write_text(key_text())
    protected = tmp_path / "protected"
    protected.write_text(key_text("secret"))
    assert application.key_is_encrypted(plain) is False
    assert application.key_is_encrypted(protected) is True


@pytest.mark.parametrize(
    "text",
    [
        "-----BEGIN OPENSSH PRIVATE KEY-----\n!!!!\n-----END OPENSSH PRIVATE KEY-----\n",
        "-----BEGIN OPENSSH PRIVATE KEY-----\nAAAAAAAA\n-----END OPENSSH PRIVATE KEY-----\n",
        "-----BEGIN RSA PRIVATE KEY-----\nnot a header\n",
    ],
)
def test_a_key_file_that_cannot_be_read_as_protected_is_not_called_protected(tmp_path, text):
    path = tmp_path / "odd"
    path.write_text(text)
    assert application.key_is_encrypted(path) is False


def test_a_missing_key_file_is_not_called_protected(tmp_path):
    assert application.key_is_encrypted(Path(tmp_path, "missing")) is False


def test_the_key_list_says_which_keys_need_a_passphrase(client, key_folder, tmp_path):
    (key_folder / "plain").write_text(key_text())
    (key_folder / "protected").write_text(key_text("secret"))

    body = client.get("/api/ssh-keys", headers=auth()).json()
    assert body["files"] == [str(key_folder / "plain"), str(key_folder / "protected")]
    assert body["encrypted"] == [str(key_folder / "protected")]
