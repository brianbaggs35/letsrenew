"""Following a request that issues or renews, so the web app can show what it is doing."""

import subprocess
import sys
import threading

import app as application
import pytest
from test_app import auth, create_provider, insert_certificate, make_certificate

JOB = "0123456789abcdef0123456789abcdef"


@pytest.fixture(autouse=True)
def no_jobs():
    application.progress_jobs.clear()


def progress(client, job=JOB):
    return client.get(f"/api/progress/{job}", headers=auth())


def fake_certbot_command(monkeypatch, script):
    """Makes Certbot a short Python script, run for real so that its lines are read as they come."""
    real = subprocess.Popen

    def popen(command, **kwargs):
        return real([sys.executable, "-c", script], **kwargs)

    monkeypatch.setattr(application.subprocess, "Popen", popen)


def follow(job_id=JOB):
    job = application.start_progress(job_id)
    application.current_progress.set(job)
    return job


def test_the_lines_certbot_prints_are_kept_and_returned(monkeypatch):
    fake_certbot_command(
        monkeypatch,
        "import os, sys; print('Waiting 10 seconds'); print('warning', file=sys.stderr); "
        "print(os.environ['PYTHONUNBUFFERED'] + os.environ['TOKEN'])",
    )
    job = follow()

    result = application.run_certbot(["certbot"], {"TOKEN": "x"})

    assert result.returncode == 0
    assert result.stdout == "Waiting 10 seconds\n1x\n"
    assert result.stderr == "warning\n"
    assert sorted(job.lines) == ["1x", "Waiting 10 seconds", "warning"]
    application.current_progress.set(None)


def test_certbot_that_runs_too_long_is_stopped(monkeypatch):
    fake_certbot_command(monkeypatch, "import time; time.sleep(30)")
    monkeypatch.setattr(application, "CERTBOT_TIMEOUT_SECONDS", 0.2)

    with pytest.raises(subprocess.TimeoutExpired):
        application.run_certbot(["certbot"], {})


def test_waiting_for_another_certbot_run_is_said(monkeypatch):
    job = follow()
    application.CERTBOT_LOCK.acquire()
    timer = threading.Timer(0.1, application.CERTBOT_LOCK.release)
    timer.start()

    with application.certbot_turn():
        assert application.CERTBOT_LOCK.locked()

    assert list(job.lines) == ["Waiting for another certificate to finish first"]
    assert not application.CERTBOT_LOCK.locked()
    application.current_progress.set(None)


def test_only_the_latest_requests_and_lines_are_remembered(monkeypatch):
    monkeypatch.setattr(application, "PROGRESS_JOB_LIMIT", 2)
    for number in range(4):
        application.start_progress(f"{number:032x}")
    assert list(application.progress_jobs) == [f"{2:032x}", f"{3:032x}"]

    job = application.start_progress(JOB)
    application.report_line("  ", job)
    for number in range(application.PROGRESS_LINE_LIMIT + 1):
        application.report_line("x" * 1000 if number else "first", job)
    assert len(job.lines) == application.PROGRESS_LINE_LIMIT
    assert len(job.lines[-1]) == application.PROGRESS_LINE_LENGTH


def test_nothing_is_reported_for_a_request_that_is_not_followed():
    application.current_progress.set(None)
    application.report_line("lost")
    application.report_stage("copy", "example.com")
    assert application.progress_jobs == {}


def test_issuing_can_be_followed(client, monkeypatch, tmp_path):
    provider_id = create_provider(client)
    monkeypatch.setattr(application, "ensure_plugin", lambda package: None)
    monkeypatch.setattr(application, "LE_DIR", tmp_path / "letsencrypt")
    seen = []

    def certbot(command, environment):
        # What the web app would be told while Certbot is running.
        seen.append(progress(client).json())
        application.report_line("Waiting 10 seconds for DNS changes to propagate")
        live = application.LE_DIR / "live" / "followed.example"
        live.mkdir(parents=True, exist_ok=True)
        make_certificate(live / "fullchain.pem")
        (live / "privkey.pem").write_text("key")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(application, "run_certbot", certbot)
    response = client.post(
        "/api/certificates/issue",
        headers={**auth(), "X-Progress-Id": JOB},
        json={
            "name": "followed.example",
            "domains": ["followed.example"],
            "email": "a@b.test",
            "provider_id": provider_id,
            "deploy_path": str(tmp_path / "copy"),
        },
    )

    assert response.status_code == 202, response.text
    assert seen == [
        {"certificate": "followed.example", "stage": "certbot", "completed": 0, "lines": []}
    ]
    finished = progress(client).json()
    assert finished["stage"] == "copy"
    assert finished["lines"] == [
        "Waiting 10 seconds for DNS changes to propagate",
        "Certbot issued the certificate",
        f"Copied the certificate to {tmp_path / 'copy'}",
    ]


@pytest.mark.parametrize("header", [None, "not-an-id"])
def test_a_request_without_a_usable_id_is_not_followed(client, managed, monkeypatch, header):
    monkeypatch.setattr(
        application, "run_renewal", lambda row, force: subprocess.CompletedProcess([], 0, "", "")
    )
    monkeypatch.setattr(application, "deliver_certificate", lambda row: None)
    headers = auth() if header is None else {**auth(), "X-Progress-Id": header}

    assert client.post(f"/api/certificates/{managed}/renew", headers=headers).status_code == 200
    assert application.progress_jobs == {}


def test_an_unknown_request_is_not_found(client):
    assert progress(client).status_code == 404


def test_progress_needs_a_session(client):
    assert client.get(f"/api/progress/{JOB}").status_code == 401


def test_renewing_several_says_how_many_are_finished(client, monkeypatch):
    provider_id = create_provider(client)
    client.put("/api/settings", headers=auth(), json={"acme_email": "a@b.test"})
    ids = [
        insert_certificate(name, provider_id=provider_id) for name in ("one.example", "two.example")
    ]
    seen = []

    def issue(name, *args):
        application.report_stage("certbot", name)
        seen.append(progress(client).json())

    monkeypatch.setattr(application, "issue_certificate", issue)

    response = client.post(
        "/api/certificates/renew-many",
        headers={**auth(), "X-Progress-Id": JOB},
        json={"certificate_ids": [str(each) for each in ids], "provider_id": provider_id},
    )

    assert response.status_code == 200, response.text
    assert [(each["certificate"], each["completed"]) for each in seen] == [
        ("one.example", 0),
        ("two.example", 1),
    ]
