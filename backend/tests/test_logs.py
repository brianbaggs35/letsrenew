import subprocess

import app as application
import pytest
from app import db
from fastapi import HTTPException
from test_app import MISSING_ID, auth, create_provider, insert_certificate, make_certificate
from test_deployment import add_hook
from test_remote import trusted_connection


def logs(client, **query):
    response = client.get("/api/logs", headers=auth(), params=query)
    assert response.status_code == 200, response.text
    return response.json()


def one_log(client, log_id):
    response = client.get(f"/api/logs/{log_id}", headers=auth())
    assert response.status_code == 200, response.text
    return response.json()


def messages(client, **query):
    return [(entry["level"], entry["message"]) for entry in logs(client, **query)["logs"]]


def test_logs_need_a_session(client):
    assert client.get("/api/logs").status_code == 401


def test_logs_come_newest_first_and_can_be_filtered(client):
    application.log_event("a.example", "info", "first")
    application.log_event("b.example", "error", "second", "it broke")
    application.log_event("a.example", "warning", "third")

    everything = logs(client)
    assert [entry["message"] for entry in everything["logs"]] == ["third", "second", "first"]
    assert everything["has_more"] is False
    second = everything["logs"][1]
    assert second["certificate"] == "b.example"
    assert second["level"] == "error"
    assert second["detail"] == "it broke"
    assert second["created_at"].endswith("+00:00")

    assert messages(client, certificate="a.example") == [
        ("warning", "third"),
        ("info", "first"),
    ]
    assert messages(client, level="error") == [("error", "second")]
    assert messages(client, certificate="a.example", level="error") == []


def test_logs_are_paged_with_the_last_id(client):
    for number in range(5):
        application.log_event("a.example", "info", f"event {number}")

    page = logs(client, limit=2)
    assert [entry["message"] for entry in page["logs"]] == ["event 4", "event 3"]
    assert page["has_more"] is True
    page = logs(client, limit=2, before=page["logs"][-1]["id"])
    assert [entry["message"] for entry in page["logs"]] == ["event 2", "event 1"]
    assert page["has_more"] is True
    page = logs(client, limit=2, before=page["logs"][-1]["id"])
    assert [entry["message"] for entry in page["logs"]] == ["event 0"]
    assert page["has_more"] is False


@pytest.mark.parametrize(
    "query",
    [
        {"level": "debug"},
        {"limit": 0},
        {"limit": application.MAX_LOG_PAGE_SIZE + 1},
        {"before": 0},
        {"before": application.MAX_ROW_ID + 1},
        {"certificate": "x" * 101},
    ],
)
def test_logs_reject_values_outside_their_range(client, query):
    assert client.get("/api/logs", headers=auth(), params=query).status_code == 422


def test_a_log_keeps_its_text_clean_and_short(client):
    application.log_event(
        "a.example", "error", "bad\x00 bytes", "x\x00" * application.LOG_DETAIL_LIMIT
    )
    [entry] = logs(client)["logs"]
    assert entry["message"] == "bad bytes"
    assert one_log(client, entry["id"])["detail"] == "x" * application.LOG_DETAIL_LIMIT


def test_one_log_has_all_of_its_output_and_the_list_only_its_end(client):
    output = "first line\n" + "x" * application.LOG_PREVIEW_LIMIT + "\nthe last line"
    application.log_event("a.example", "error", "it failed", output)

    [listed] = logs(client)["logs"]
    assert listed["detail"] == f"…{output[-application.LOG_PREVIEW_LIMIT :]}"
    assert one_log(client, listed["id"]) == {**listed, "detail": output}


def test_one_log_without_output(client):
    application.log_event("a.example", "info", "quiet")
    [listed] = logs(client)["logs"]
    assert one_log(client, listed["id"])["detail"] is None


def test_one_log_needs_a_session(client):
    assert client.get("/api/logs/1").status_code == 401


@pytest.mark.parametrize(
    ("log_id", "status"),
    [(999_999, 404), (0, 422), (application.MAX_ROW_ID + 1, 422), ("latest", 422)],
)
def test_a_log_that_does_not_exist(client, log_id, status):
    assert client.get(f"/api/logs/{log_id}", headers=auth()).status_code == status


def test_certbot_output_keeps_both_streams_and_the_end():
    result = subprocess.CompletedProcess([], 1, "Requesting a certificate\n", "Challenge failed\n")
    assert application.certbot_output(result) == "Requesting a certificate\nChallenge failed"
    silent = subprocess.CompletedProcess([], 0, "", "")
    assert application.certbot_output(silent) == ""
    long = subprocess.CompletedProcess([], 1, "a" * application.LOG_DETAIL_LIMIT, "the reason")
    kept = application.certbot_output(long)
    assert len(kept) == application.LOG_DETAIL_LIMIT
    assert kept.endswith("\nthe reason")


def test_a_log_that_cannot_be_written_does_not_stop_the_work(client, monkeypatch, capsys):
    def broken():
        raise RuntimeError("database is down")

    monkeypatch.setattr(application, "db", broken)
    application.log_event("a.example", "info", "never stored")
    assert "Could not log 'never stored' for a.example: database is down" in capsys.readouterr().out


def test_logs_older_than_the_retention_period_are_removed(client):
    application.log_event("a.example", "info", "old")
    application.log_event("a.example", "info", "recent")
    with db() as connection:
        connection.execute(
            "UPDATE certificate_logs SET created_at = now() - make_interval(days => %s) "
            "WHERE message = 'old'",
            (application.LOG_RETENTION_DAYS + 1,),
        )
    application.prune_logs()
    assert messages(client) == [("info", "recent")]


def test_an_upgraded_database_gets_the_logs_table(client):
    with db() as connection:
        connection.execute("DROP TABLE certificate_logs")
    application.initialize()
    application.log_event("a.example", "info", "after the upgrade")
    assert messages(client) == [("info", "after the upgrade")]


def test_failure_text_hides_unexpected_errors():
    assert application.failure_text(HTTPException(502, "The host said no")) == "The host said no"
    assert "server log" in application.failure_text(RuntimeError("/secret/path"))
    assert "/secret/path" not in application.failure_text(RuntimeError("/secret/path"))


def issue_request(provider_id):
    return {
        "name": "again.example",
        "domains": ["again.example"],
        "email": "admin@example.test",
        "provider_id": provider_id,
    }


def fake_certbot_success(command, environment):
    live = application.LE_DIR / "live" / "again.example"
    live.mkdir(parents=True, exist_ok=True)
    make_certificate(live / "fullchain.pem")
    (live / "privkey.pem").write_text("issued key")
    return subprocess.CompletedProcess(command, 0, "", "")


def test_issuing_logs_the_certbot_result_and_the_copy(client, monkeypatch, tmp_path):
    provider_id = create_provider(client)
    monkeypatch.setattr(application, "ensure_plugin", lambda package: None)
    monkeypatch.setattr(application, "LE_DIR", tmp_path / "letsencrypt")
    monkeypatch.setattr(application, "run_certbot", fake_certbot_success)
    request = {**issue_request(provider_id), "deploy_path": str(tmp_path / "copy")}

    assert client.post("/api/certificates/issue", headers=auth(), json=request).status_code == 202

    assert messages(client, certificate="again.example") == [
        ("info", f"Copied the certificate to {tmp_path / 'copy'}"),
        ("info", "Certbot issued the certificate"),
    ]


def test_a_failed_issue_logs_what_certbot_said(client, monkeypatch, tmp_path):
    provider_id = create_provider(client)
    monkeypatch.setattr(application, "ensure_plugin", lambda package: None)
    monkeypatch.setattr(application, "LE_DIR", tmp_path / "letsencrypt")
    monkeypatch.setattr(
        application,
        "run_certbot",
        lambda command, environment: subprocess.CompletedProcess(
            command, 1, "", "DNS record missing"
        ),
    )

    response = client.post(
        "/api/certificates/issue", headers=auth(), json=issue_request(provider_id)
    )

    assert response.status_code == 502
    [entry] = logs(client)["logs"]
    assert entry["level"] == "error"
    assert entry["message"] == "Certbot could not issue the certificate"
    assert entry["detail"] == "DNS record missing"


def test_a_failed_copy_is_logged_and_still_fails(client, monkeypatch):
    def refuse(*args):
        raise HTTPException(500, "Certificate file is missing: /x/fullchain.pem")

    monkeypatch.setattr(application, "deploy_certificate", refuse)
    target = {
        "name": "copy.example",
        "location": "local",
        "cert_path": "/x/fullchain.pem",
        "key_path": "/x/privkey.pem",
        "deploy_path": "/deploy/copy",
    }
    with pytest.raises(HTTPException):
        application.deliver_certificate(target)
    [entry] = logs(client)["logs"]
    assert entry["level"] == "error"
    assert entry["message"] == "Could not copy the certificate to /deploy/copy"
    assert entry["detail"] == "Certificate file is missing: /x/fullchain.pem"


def test_a_certificate_without_a_destination_logs_no_copy(client, monkeypatch):
    target = {
        "name": "plain.example",
        "location": "local",
        "cert_path": "/x/fullchain.pem",
        "key_path": "/x/privkey.pem",
        "deploy_path": None,
    }
    application.deliver_certificate(target)
    assert logs(client)["logs"] == []


def test_a_remote_copy_says_which_machine_it_went_to(client, remote, managed, tmp_path):
    connection_id = trusted_connection(client, remote)
    with db() as connection:
        row = connection.execute("SELECT * FROM certificates WHERE id = %s", (managed,)).fetchone()
    application.deliver_certificate(
        {
            **row,
            "location": "remote",
            "remote_connection_id": connection_id,
            "remote_deploy_path": "/srv/tls",
        }
    )
    assert messages(client) == [
        ("info", "Copied the certificate to /srv/tls on the remote machine")
    ]


def test_renewing_by_hand_logs_the_request_and_the_result(client, managed, deploy_dir, monkeypatch):
    monkeypatch.setattr(
        application, "run_renewal", lambda row, force: subprocess.CompletedProcess([], 0, "", "")
    )
    assert client.post(f"/api/certificates/{managed}/renew", headers=auth()).status_code == 200
    assert messages(client) == [
        ("info", "Certbot renewed the certificate"),
        ("info", "Renewing now: requested in the app"),
    ]


def test_a_failed_manual_renewal_logs_certbots_answer(client, managed, monkeypatch):
    monkeypatch.setattr(
        application,
        "run_renewal",
        lambda row, force: subprocess.CompletedProcess([], 1, "", "Challenge failed"),
    )
    assert client.post(f"/api/certificates/{managed}/renew", headers=auth()).status_code == 502
    [entry, _requested] = logs(client)["logs"]
    assert entry["level"] == "error"
    assert entry["message"] == "Certbot could not renew the certificate"
    assert entry["detail"] == "Challenge failed"


def test_a_renewal_that_cannot_start_is_logged(client, managed):
    with db() as connection:
        connection.execute("UPDATE certificates SET provider_id = NULL")
    assert client.post(f"/api/certificates/{managed}/renew", headers=auth()).status_code == 409
    [entry, _requested] = logs(client)["logs"]
    assert entry["level"] == "error"
    assert entry["message"] == "Renewal could not start"
    assert entry["detail"] == "DNS provider for managed.example is missing"


def test_hook_outcomes_are_logged(client, managed, deploy_dir, monkeypatch):
    add_hook(client, managed, name="Works", directory=str(deploy_dir / "ok"))
    add_hook(client, managed, name="Breaks", directory=str(deploy_dir / "broken"))
    (deploy_dir / "broken").write_text("a file where a directory should be")
    monkeypatch.setattr(
        application, "run_renewal", lambda row, force: subprocess.CompletedProcess([], 0, "", "")
    )
    assert client.post(f"/api/certificates/{managed}/renew", headers=auth()).status_code == 200

    by_message = {entry["message"]: entry for entry in logs(client)["logs"]}
    assert by_message['Hook "Works" worked']["level"] == "info"
    assert by_message['Hook "Works" worked']["detail"].startswith("Copied")
    broken = by_message['Hook "Breaks" failed']
    assert broken["level"] == "error"
    assert broken["detail"] == "The hook failed. See the server log for details."


def renew_when_due(managed, monkeypatch, **result):
    with db() as connection:
        connection.execute(
            "UPDATE certificates SET cert_path = %s WHERE id = %s",
            (str(make_certificate(application.DATA_DIR / "soon.pem", expires_in_days=3)), managed),
        )
    monkeypatch.setattr(application, "deliver_certificate", lambda row: None)
    monkeypatch.setattr(application, "run_deploy_hooks", lambda certificate_id: [])
    monkeypatch.setattr(
        application,
        "run_renewal",
        lambda row, force=False: subprocess.CompletedProcess([], **result),
    )
    application.renew_due_certificates()


def test_the_automatic_renewal_logs_why_it_started_and_how_it_went(client, managed, monkeypatch):
    renew_when_due(managed, monkeypatch, returncode=0, stdout="", stderr="")
    assert messages(client) == [
        ("info", "Certbot renewed the certificate"),
        ("info", "Renewing automatically: 2 days left"),
    ]


def test_the_automatic_renewal_logs_a_certbot_failure(client, managed, monkeypatch):
    renew_when_due(managed, monkeypatch, returncode=1, stdout="", stderr="Rate limited")
    [entry, _started] = logs(client)["logs"]
    assert entry["level"] == "error"
    assert entry["detail"] == "Rate limited"


def test_the_automatic_renewal_logs_an_unexpected_failure_without_its_details(
    client, managed, monkeypatch
):
    monkeypatch.setattr(application, "ensure_plugin", lambda package: None)
    with db() as connection:
        connection.execute(
            "UPDATE certificates SET cert_path = %s WHERE id = %s",
            (str(make_certificate(application.DATA_DIR / "soon.pem", expires_in_days=3)), managed),
        )

    def explode(row, force=False):
        raise RuntimeError("/private/path exploded")

    monkeypatch.setattr(application, "run_renewal", explode)
    application.renew_due_certificates()
    [entry, _started] = logs(client)["logs"]
    assert entry["message"] == "Automatic renewal failed"
    assert "/private/path" not in entry["detail"]


def test_a_remote_certificate_that_cannot_be_read_is_logged_as_a_warning(client, remote, tmp_path):
    (remote.files / "fullchain.pem").write_bytes(make_certificate(tmp_path / "r.pem").read_bytes())
    connection_id = trusted_connection(client, remote)
    response = client.post(
        "/api/certificates/import",
        headers=auth(),
        json={
            "name": "far.example",
            "location": "remote",
            "remote_connection_id": connection_id,
            "cert_path": "/fullchain.pem",
        },
    )
    assert response.status_code == 200
    (remote.files / "fullchain.pem").unlink()

    application.refresh_remote_certificates()

    [warning, _imported] = logs(client)["logs"]
    assert warning["level"] == "warning"
    assert warning["certificate"] == "far.example"
    assert warning["message"] == "Could not read the certificate on its remote machine"


def test_importing_and_forgetting_a_certificate_is_logged(client, tmp_path, monkeypatch):
    monkeypatch.setattr(application, "CERTIFICATES_DIR", tmp_path)
    make_certificate(tmp_path / "site.pem")
    headers = auth()
    response = client.post(
        "/api/certificates/import",
        headers=headers,
        json={"name": "site.example", "cert_path": str(tmp_path / "site.pem")},
    )
    assert response.status_code == 200
    [certificate] = client.get("/api/certificates", headers=headers).json()
    forgotten = client.delete(f"/api/certificates/{certificate['id']}", headers=headers)
    assert forgotten.status_code == 200

    assert messages(client, certificate="site.example") == [
        ("info", "Stopped tracking the certificate"),
        ("info", f"Started tracking the certificate at {tmp_path / 'site.pem'}"),
    ]
    unknown = client.delete(f"/api/certificates/{MISSING_ID}", headers=headers)
    assert unknown.status_code == 404


def test_automation_changes_are_logged(client):
    certificate_id = insert_certificate()
    headers = auth()
    [automation] = client.get("/api/automations", headers=headers).json()
    client.put(f"/api/automations/{automation['id']}", headers=headers, json={"enabled": False})
    client.put(f"/api/automations/{automation['id']}", headers=headers, json={"enabled": True})
    client.post(f"/api/certificates/{certificate_id}/automation", headers=headers)
    client.delete(f"/api/automations/{automation['id']}", headers=headers)

    assert messages(client) == [
        ("info", "Automatic renewal turned off"),
        ("info", "Automatic renewal turned on"),
        ("info", "Automatic renewal turned on"),
        ("info", "Automatic renewal paused"),
    ]
