import io
import json
import re
import time

import app as application
import pytest
from app import db, setup_gate
from fastapi.testclient import TestClient
from test_app import auth

CODE_PATTERN = re.compile(r"Setup code: ([A-Z2-9]{4}-[A-Z2-9]{4}-[A-Z2-9]{4})")
PASSWORD = "a-good-long-password"


@pytest.fixture
def fresh_install(client):
    """A database with no administrator account yet, as on the very first start."""
    with db() as connection:
        saved = connection.execute("SELECT * FROM admin_account WHERE id = 1").fetchone()
        connection.execute("DELETE FROM admin_account")
    setup_gate.close()
    yield client
    setup_gate.close()
    with db() as connection:
        connection.execute("DELETE FROM admin_account")
        connection.execute("DELETE FROM admin_sessions")
        connection.execute(
            "INSERT INTO admin_account (id, password_hash, user_handle, username, "
            "setup_completed) VALUES (%s, %s, %s, %s, %s)",
            (
                saved["id"],
                saved["password_hash"],
                saved["user_handle"],
                saved["username"],
                saved["setup_completed"],
            ),
        )


def printed_code(capsys):
    codes = CODE_PATTERN.findall(capsys.readouterr().out)
    assert codes, "no setup code was printed"
    return codes[-1]


def start_setup(client, capsys):
    """Opens the wizard the way a person does: reads the code from the log, enters it."""
    assert client.get("/api/setup/status").json() == {"state": "needs_account"}
    code = printed_code(capsys)
    verified = client.post("/api/setup/verify", json={"code": code})
    assert verified.status_code == 200, verified.text
    return verified.json()["setup_token"]


def create_account(client, token, **overrides):
    return client.post(
        "/api/setup/account",
        headers={"X-Setup-Token": token},
        json={"username": "brian", "password": PASSWORD, **overrides},
    )


def test_an_install_with_an_account_is_already_set_up(client):
    assert client.get("/api/setup/status").json() == {"state": "complete"}
    assert client.post("/api/setup/verify", json={"code": "AAAA-AAAA-AAAA"}).status_code == 404
    assert create_account(client, "anything").status_code == 404


def test_the_status_prints_a_code_and_needs_no_sign_in(fresh_install, capsys):
    assert fresh_install.get("/api/setup/status").json() == {"state": "needs_account"}
    code = printed_code(capsys)
    assert re.fullmatch(r"[A-Z2-9]{4}(-[A-Z2-9]{4}){2}", code)
    assert fresh_install.get("/api/setup/status").json() == {"state": "needs_account"}
    assert not CODE_PATTERN.search(capsys.readouterr().out)


def test_the_code_is_printed_when_the_app_starts_without_an_account(fresh_install, capsys):
    with TestClient(application.app):
        assert printed_code(capsys)


def test_nothing_is_printed_when_the_app_starts_with_an_account(client, capsys):
    capsys.readouterr()
    with TestClient(application.app):
        pass
    assert not CODE_PATTERN.search(capsys.readouterr().out)


def test_a_wrong_code_is_refused_and_too_many_replace_it(fresh_install, capsys):
    fresh_install.get("/api/setup/status")
    first = printed_code(capsys)
    for _ in range(application.SETUP_MAX_WRONG_CODES - 1):
        refused = fresh_install.post("/api/setup/verify", json={"code": "WRONG-CODE-HERE"})
        assert refused.status_code == 401
        assert "not the setup code" in refused.json()["detail"]
    last = fresh_install.post("/api/setup/verify", json={"code": "WRONG-CODE-HERE"})
    assert last.status_code == 401
    assert "new code was printed" in last.json()["detail"]

    second = printed_code(capsys)
    assert second != first
    assert fresh_install.post("/api/setup/verify", json={"code": first}).status_code == 401
    assert fresh_install.post("/api/setup/verify", json={"code": second}).status_code == 200


def test_the_code_works_once_and_ignores_case_and_dashes(fresh_install, capsys):
    fresh_install.get("/api/setup/status")
    code = printed_code(capsys)
    loose = code.lower().replace("-", " ")
    first = fresh_install.post("/api/setup/verify", json={"code": f"  {loose} "})
    assert first.status_code == 200
    assert fresh_install.post("/api/setup/verify", json={"code": code}).status_code == 401


def test_the_account_needs_the_pass_from_the_code(fresh_install, capsys):
    token = start_setup(fresh_install, capsys)
    assert (
        fresh_install.post(
            "/api/setup/account", json={"username": "brian", "password": PASSWORD}
        ).status_code
        == 401
    )
    assert create_account(fresh_install, "not-the-pass").status_code == 401
    assert create_account(fresh_install, "x" * 200).status_code == 401
    assert fresh_install.get("/api/setup/status").json() == {"state": "needs_account"}
    assert create_account(fresh_install, token).status_code == 200


def test_a_username_and_a_long_enough_password_are_required(fresh_install, capsys):
    token = start_setup(fresh_install, capsys)
    for overrides in (
        {"username": "ab"},
        {"username": "has space"},
        {"username": "x" * 33},
        {"password": "short"},
    ):
        assert create_account(fresh_install, token, **overrides).status_code == 422


def test_creating_the_account_signs_in_and_shuts_the_door(fresh_install, capsys):
    token = start_setup(fresh_install, capsys)
    created = create_account(fresh_install, token)
    assert created.status_code == 200, created.text
    session = {"Authorization": f"Bearer {created.json()['token']}"}
    assert fresh_install.get("/api/profile", headers=session).json()["username"] == "brian"
    assert fresh_install.get("/api/setup/status").json() == {"state": "in_progress"}

    # The pass is gone, so nobody can create a second account or replay the first request.
    assert create_account(fresh_install, token).status_code == 404
    assert (
        fresh_install.post("/api/setup/verify", json={"code": "AAAA-AAAA-AAAA"}).status_code == 404
    )

    with db() as connection:
        stored = connection.execute("SELECT * FROM admin_account WHERE id = 1").fetchone()
    assert stored["username"] == "brian"
    assert PASSWORD not in stored["password_hash"]
    assert application.verify_password(PASSWORD, stored["password_hash"])
    assert stored["setup_completed"] is False

    login = fresh_install.post("/api/login", json={"username": "Brian", "password": PASSWORD})
    assert login.status_code == 200


def test_two_people_cannot_both_create_the_account(fresh_install, capsys, monkeypatch):
    token = start_setup(fresh_install, capsys)
    # The other person's account lands between this request's check and its insert.
    monkeypatch.setattr(application, "setup_state", lambda: "needs_account")
    with db() as connection:
        connection.execute(
            "INSERT INTO admin_account (id, password_hash, user_handle, username) "
            "VALUES (1, 'x', 'y', 'someone')"
        )
    assert create_account(fresh_install, token).status_code == 404


def test_an_expired_pass_needs_a_new_code(fresh_install, capsys, monkeypatch):
    token = start_setup(fresh_install, capsys)
    monkeypatch.setattr(setup_gate, "_pass_expires", time.monotonic() - 1)

    assert create_account(fresh_install, token).status_code == 401
    assert fresh_install.get("/api/setup/status").json() == {"state": "needs_account"}
    replacement = printed_code(capsys)
    assert fresh_install.post("/api/setup/verify", json={"code": replacement}).status_code == 200


def test_a_pass_that_is_still_good_keeps_its_code_from_being_replaced(fresh_install, capsys):
    start_setup(fresh_install, capsys)
    assert fresh_install.get("/api/setup/status").json() == {"state": "needs_account"}
    assert not CODE_PATTERN.search(capsys.readouterr().out)


def finish_account(client, capsys):
    token = start_setup(client, capsys)
    return {"Authorization": f"Bearer {create_account(client, token).json()['token']}"}


def test_the_rest_of_setup_needs_the_new_administrator(fresh_install, capsys):
    session = finish_account(fresh_install, capsys)
    body = {"email": "me@example.com", "staging": False}
    assert fresh_install.post("/api/setup/letsencrypt/test", json=body).status_code == 401
    assert fresh_install.post("/api/setup/complete").status_code == 401
    assert fresh_install.post("/api/setup/complete", headers=session).status_code == 200


def test_letsencrypt_can_be_tested_before_setup_is_finished(fresh_install, capsys, monkeypatch):
    session = finish_account(fresh_install, capsys)
    asked = []

    def directory(url):
        asked.append(url)
        return {"meta": {"termsOfService": "https://letsencrypt.org/terms"}}

    monkeypatch.setattr(application, "fetch_acme_directory", directory)
    production = fresh_install.post(
        "/api/setup/letsencrypt/test",
        headers=session,
        json={"email": "me@example.com", "staging": False},
    )
    assert production.json() == {
        "status": "ok",
        "server": "production",
        "terms_of_service": "https://letsencrypt.org/terms",
    }
    staging = fresh_install.post(
        "/api/setup/letsencrypt/test",
        headers=session,
        json={"email": "me@example.com", "staging": True},
    )
    assert staging.json()["server"] == "staging"
    assert asked == [
        "https://acme-v02.api.letsencrypt.org/directory",
        "https://acme-staging-v02.api.letsencrypt.org/directory",
    ]
    bad_email = fresh_install.post(
        "/api/setup/letsencrypt/test", headers=session, json={"email": "nope"}
    )
    assert bad_email.status_code == 422


@pytest.mark.parametrize("reply", [{}, {"meta": "text"}, {"meta": {"termsOfService": 4}}, []])
def test_letsencrypt_test_copes_with_an_unexpected_directory(
    fresh_install, capsys, monkeypatch, reply
):
    session = finish_account(fresh_install, capsys)
    monkeypatch.setattr(application, "fetch_acme_directory", lambda url: reply)
    response = fresh_install.post(
        "/api/setup/letsencrypt/test", headers=session, json={"email": "me@example.com"}
    )
    assert response.status_code == 200
    assert response.json()["terms_of_service"] is None


def test_letsencrypt_test_says_when_it_cannot_be_reached(fresh_install, capsys, monkeypatch):
    session = finish_account(fresh_install, capsys)

    def unreachable(url):
        raise OSError("name resolution failed")

    monkeypatch.setattr(application, "fetch_acme_directory", unreachable)
    response = fresh_install.post(
        "/api/setup/letsencrypt/test", headers=session, json={"email": "me@example.com"}
    )
    assert response.status_code == 502
    assert "Could not reach Let's Encrypt" in response.json()["detail"]


def test_the_directory_is_read_from_a_fixed_address_only(monkeypatch):
    opened = []

    def urlopen(url, timeout):
        opened.append((url, timeout))
        return io.BytesIO(json.dumps({"meta": {}}).encode())

    monkeypatch.setattr(application.urllib.request, "urlopen", urlopen)
    url = application.LETSENCRYPT_DIRECTORIES[False]
    assert application.fetch_acme_directory(url) == {"meta": {}}
    assert opened == [(url, 10)]
    with pytest.raises(ValueError, match="Unexpected"):
        application.fetch_acme_directory("http://example.com/directory")
    with pytest.raises(ValueError, match="Unexpected"):
        application.fetch_acme_directory("file:///etc/passwd")


def test_finishing_setup_closes_every_setup_route_for_good(fresh_install, capsys, monkeypatch):
    session = finish_account(fresh_install, capsys)
    assert fresh_install.post("/api/setup/complete", headers=session).json() == {
        "state": "complete"
    }
    assert fresh_install.get("/api/setup/status").json() == {"state": "complete"}

    monkeypatch.setattr(application, "fetch_acme_directory", lambda url: {})
    for path, body in (
        ("/api/setup/verify", {"code": "AAAA-AAAA-AAAA"}),
        ("/api/setup/account", {"username": "again", "password": PASSWORD}),
        ("/api/setup/letsencrypt/test", {"email": "me@example.com"}),
        ("/api/setup/complete", None),
    ):
        outcome = fresh_install.post(path, headers=session, json=body)
        assert outcome.status_code == 404, path
    assert not CODE_PATTERN.search(capsys.readouterr().out)


def test_the_username_can_be_changed_with_the_password(client):
    wrong = client.put(
        "/api/profile/username",
        headers=auth(),
        json={"username": "renamed", "current_password": "nope"},
    )
    assert wrong.status_code == 403
    invalid = client.put(
        "/api/profile/username",
        headers=auth(),
        json={"username": "no spaces", "current_password": "test-admin-password"},
    )
    assert invalid.status_code == 422
    try:
        changed = client.put(
            "/api/profile/username",
            headers=auth(),
            json={"username": "renamed", "current_password": "test-admin-password"},
        )
        assert changed.json() == {"username": "renamed"}
        assert client.get("/api/profile", headers=auth()).json()["username"] == "renamed"
        assert (
            client.post(
                "/api/login", json={"username": "admin", "password": "test-admin-password"}
            ).status_code
            == 401
        )
        assert (
            client.post(
                "/api/login", json={"username": "renamed", "password": "test-admin-password"}
            ).status_code
            == 200
        )
    finally:
        with db() as connection:
            connection.execute("UPDATE admin_account SET username = 'admin' WHERE id = 1")


def test_the_profile_has_no_username_without_an_account(client):
    with db() as connection:
        row = connection.execute("SELECT * FROM admin_account WHERE id = 1").fetchone()
        connection.execute("DELETE FROM admin_account")
    try:
        assert client.get("/api/profile", headers=auth()).json()["username"] == ""
    finally:
        with db() as connection:
            connection.execute(
                "INSERT INTO admin_account (id, password_hash, user_handle, username, "
                "setup_completed) VALUES (%s, %s, %s, %s, %s)",
                (
                    row["id"],
                    row["password_hash"],
                    row["user_handle"],
                    row["username"],
                    row["setup_completed"],
                ),
            )
