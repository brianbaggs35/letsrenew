import os
import tempfile

import paramiko
import pytest
from cryptography.fernet import Fernet

# The application reads its configuration when it is imported, so this runs before any test
# module imports it.
TEST_DATA_DIR = tempfile.TemporaryDirectory(prefix="letsrenew-test-")
os.environ["DATA_DIR"] = TEST_DATA_DIR.name
os.environ.setdefault("LETSRENEW_DATABASE_URL", "host=127.0.0.1 dbname=letsrenew user=letsrenew")
os.environ["CERTIFICATES_DIR"] = TEST_DATA_DIR.name
os.environ["APP_PASSWORD"] = "test-admin-password"
os.environ["APP_ENCRYPTION_KEY"] = Fernet.generate_key().decode()


@pytest.fixture
def client():
    from app import app, db
    from fastapi.testclient import TestClient

    with db() as connection:
        connection.execute(
            "TRUNCATE admin_sessions, passkey_challenges, passkeys, renewal_automations, "
            "hook_assignments, deploy_hooks, certificates, providers, settings, "
            "remote_connections, certificate_logs "
            "RESTART IDENTITY"
        )
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def remote(tmp_path):
    """An SSH/SFTP server whose "file system" is a directory of the test machine."""
    from ssh_stub import RemoteMachine

    files = tmp_path / "remote-files"
    files.mkdir()
    machine = RemoteMachine(files, paramiko.ECDSAKey.generate())
    yield machine
    machine.close()


@pytest.fixture
def shell_only_remote(tmp_path):
    """A machine with no SFTP that runs commands with a real shell; its paths are real paths."""
    from ssh_stub import RemoteMachine

    files = tmp_path / "shell-files"
    files.mkdir()
    machine = RemoteMachine(files, paramiko.ECDSAKey.generate(), sftp=False, real_shell=True)
    yield machine
    machine.close()


@pytest.fixture
def deploy_dir(tmp_path, monkeypatch):
    """The mounted deployment directory."""
    import app as application

    directory = tmp_path / "deploy"
    directory.mkdir()
    monkeypatch.setattr(application, "DEPLOY_DIR", directory)
    return directory


@pytest.fixture
def managed(client, tmp_path):
    """A managed certificate whose Certbot files (all four) exist, as after an issue."""
    from test_app import insert_certificate, make_certificate

    live = tmp_path / "letsencrypt" / "live" / "managed.example"
    live.mkdir(parents=True)
    make_certificate(live / "fullchain.pem")
    make_certificate(live / "cert.pem")
    (live / "chain.pem").write_text("chain")
    (live / "privkey.pem").write_text("private key")
    return insert_certificate(
        cert_path=str(live / "fullchain.pem"), key_path=str(live / "privkey.pem")
    )


@pytest.fixture
def key_folder(tmp_path, monkeypatch):
    """The mounted folder of SSH keys."""
    import app as application

    directory = tmp_path / "ssh-keys"
    directory.mkdir()
    monkeypatch.setattr(application, "SSH_KEYS_DIR", directory)
    return directory
