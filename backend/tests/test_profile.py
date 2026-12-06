import json
from types import SimpleNamespace

import app as application
from app import db
from test_app import auth


def https_headers():
    return {
        **auth(),
        "Origin": "https://testserver",
        "X-Forwarded-Proto": "https",
    }


def test_password_change_hashes_password_and_revokes_old_sessions(client):
    with db() as connection:
        original_hash = connection.execute(
            "SELECT password_hash FROM admin_account WHERE id = 1"
        ).fetchone()["password_hash"]
    old_headers = auth()
    try:
        response = client.put(
            "/api/profile/password",
            headers=old_headers,
            json={
                "current_password": "test-admin-password",
                "new_password": "a-new-password-with-12-chars",
            },
        )
        assert response.status_code == 200
        new_token = response.json()["token"]
        assert new_token != "a-new-password-with-12-chars"
        assert client.get("/api/profile", headers=old_headers).status_code == 401
        assert (
            client.get("/api/profile", headers={"Authorization": f"Bearer {new_token}"}).status_code
            == 200
        )
        assert (
            client.post(
                "/api/login", json={"username": "admin", "password": "test-admin-password"}
            ).status_code
            == 401
        )
        login = client.post(
            "/api/login",
            json={"username": "admin", "password": "a-new-password-with-12-chars"},
        )
        assert login.status_code == 200
        with db() as connection:
            stored_hash = connection.execute(
                "SELECT password_hash FROM admin_account WHERE id = 1"
            ).fetchone()["password_hash"]
        assert "a-new-password-with-12-chars" not in stored_hash
        assert application.verify_password("a-new-password-with-12-chars", stored_hash)
    finally:
        with db() as connection:
            connection.execute(
                "UPDATE admin_account SET password_hash = %s WHERE id = 1",
                (original_hash,),
            )
            connection.execute("DELETE FROM admin_sessions")


def test_password_change_rejects_wrong_current_password(client):
    response = client.put(
        "/api/profile/password",
        headers=auth(),
        json={"current_password": "wrong", "new_password": "a-new-password-with-12-chars"},
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "Current password is incorrect"


def test_passkey_registration_stores_only_public_credential_data(client, monkeypatch):
    response = client.post(
        "/api/profile/passkeys/registration/options",
        headers=https_headers(),
    )
    assert response.status_code == 200
    options = response.json()
    assert options["rp"]["id"] == "testserver"
    assert options["authenticatorSelection"]["residentKey"] == "required"
    assert options["authenticatorSelection"]["userVerification"] == "required"

    credential_id = b"public-credential-id"
    public_key = b"public-key-material"
    monkeypatch.setattr(
        application,
        "verify_registration_response",
        lambda **_kwargs: SimpleNamespace(
            credential_id=credential_id,
            credential_public_key=public_key,
            sign_count=0,
        ),
    )
    client_data = json.dumps(
        {"type": "webauthn.create", "challenge": options["challenge"]}
    ).encode()
    credential = {
        "id": application.encode_base64url(credential_id),
        "rawId": application.encode_base64url(credential_id),
        "type": "public-key",
        "response": {
            "clientDataJSON": application.encode_base64url(client_data),
            "attestationObject": application.encode_base64url(b"attestation-object"),
        },
    }
    registration = client.post(
        "/api/profile/passkeys/registration/verify",
        headers=https_headers(),
        json={"name": "This device", "credential": credential},
    )
    assert registration.status_code == 200
    assert registration.json() == {
        "id": application.encode_base64url(credential_id),
        "name": "This device",
    }
    with db() as connection:
        stored = connection.execute(
            "SELECT credential_id, public_key, name FROM passkeys"
        ).fetchone()
        assert bytes(stored["credential_id"]) == credential_id
        assert bytes(stored["public_key"]) == public_key
        assert stored["name"] == "This device"

    profile = client.get("/api/profile", headers=auth()).json()
    assert profile["passkeys"][0]["id"] == application.encode_base64url(credential_id)
    removed = client.delete(
        f"/api/profile/passkeys/{application.encode_base64url(credential_id)}",
        headers=auth(),
    )
    assert removed.status_code == 200
    assert client.get("/api/profile", headers=auth()).json()["passkeys"] == []


def test_passkey_registration_requires_authentication_and_https(client):
    unauthorized = client.post(
        "/api/profile/passkeys/registration/options",
        headers={"Origin": "https://testserver", "X-Forwarded-Proto": "https"},
    )
    assert unauthorized.status_code == 401

    invalid_origin = client.post(
        "/api/passkeys/authentication/options",
        headers={"Origin": "https://attacker.example", "X-Forwarded-Proto": "https"},
    )
    assert invalid_origin.status_code == 400


def test_passkey_login_verifies_challenge_and_issues_a_session(client, monkeypatch):
    credential_id = b"existing-public-credential"
    public_key = b"existing-public-key"
    with db() as connection:
        connection.execute(
            "INSERT INTO passkeys (credential_id, public_key, sign_count, name) "
            "VALUES (%s, %s, 2, %s)",
            (credential_id, public_key, "Laptop"),
        )
        user_handle = bytes(
            connection.execute("SELECT user_handle FROM admin_account WHERE id = 1").fetchone()[
                "user_handle"
            ]
        )
    options_response = client.post(
        "/api/passkeys/authentication/options",
        headers={"Origin": "https://testserver", "X-Forwarded-Proto": "https"},
    )
    assert options_response.status_code == 200
    challenge = options_response.json()["challenge"]
    monkeypatch.setattr(
        application,
        "verify_authentication_response",
        lambda **kwargs: SimpleNamespace(new_sign_count=3),
    )
    client_data = json.dumps({"type": "webauthn.get", "challenge": challenge}).encode()
    assertion = {
        "id": application.encode_base64url(credential_id),
        "rawId": application.encode_base64url(credential_id),
        "type": "public-key",
        "response": {
            "clientDataJSON": application.encode_base64url(client_data),
            "authenticatorData": application.encode_base64url(b"authenticator-data"),
            "signature": application.encode_base64url(b"signature"),
            "userHandle": application.encode_base64url(user_handle),
        },
    }
    result = client.post(
        "/api/passkeys/authentication/verify",
        headers={"Origin": "https://testserver", "X-Forwarded-Proto": "https"},
        json={"credential": assertion},
    )
    assert result.status_code == 200
    token = result.json()["token"]
    assert token != "test-admin-password"
    assert (
        client.get("/api/profile", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    )
    with db() as connection:
        stored = connection.execute(
            "SELECT sign_count FROM passkeys WHERE credential_id = %s",
            (credential_id,),
        ).fetchone()
    assert stored["sign_count"] == 3
