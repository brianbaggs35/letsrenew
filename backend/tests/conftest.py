import os
import tempfile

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
            "certificates, providers, settings, remote_connections RESTART IDENTITY"
        )
    with TestClient(app) as test_client:
        yield test_client
