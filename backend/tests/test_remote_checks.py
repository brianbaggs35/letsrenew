"""The background check of remote certificates: DNS hiccups and machines that can't be reached."""

import asyncio
import socket

import app as application
import pytest
from test_app import auth, make_certificate
from test_logs import logs
from test_remote import trusted_connection

HOST = "firewall.example"
AGAIN = "Temporary failure in name resolution"


class Dns:
    """Resolves HOST to this machine, or answers "try again" as often as asked to."""

    def __init__(self, monkeypatch):
        self.real = socket.getaddrinfo
        self.failures = 0
        self.lookups = 0
        monkeypatch.setattr(socket, "getaddrinfo", self.getaddrinfo)
        monkeypatch.setattr(application, "DNS_RETRY_SECONDS", (0, 0))

    def getaddrinfo(self, host, port, *args, **kwargs):
        if host != HOST:
            return self.real(host, port, *args, **kwargs)
        self.lookups += 1
        if self.failures:
            self.failures -= 1
            raise socket.gaierror(socket.EAI_AGAIN, AGAIN)
        return self.real("127.0.0.1", port, *args, **kwargs)


@pytest.fixture
def dns(monkeypatch):
    return Dns(monkeypatch)


@pytest.fixture
def quick_retries(monkeypatch):
    monkeypatch.setattr(application, "REMOTE_CHECK_RETRY_SECONDS", (0, 0, 0))


def add_certificates(client, remote, *names):
    connection_id = trusted_connection(client, remote, host=HOST)
    make_certificate(remote.files / "site.pem", expires_in_days=40)
    for name in names:
        response = client.post(
            "/api/certificates/import",
            headers=auth(),
            json={
                "name": name,
                "location": "remote",
                "cert_path": "/site.pem",
                "remote_connection_id": connection_id,
            },
        )
        assert response.status_code == 200, response.text
    return connection_id


def warnings(client):
    return [entry for entry in logs(client)["logs"] if entry["level"] == "warning"]


def days_left(client):
    certificates = client.get("/api/certificates", headers=auth()).json()
    return [certificate["days_left"] for certificate in certificates]


def test_a_dns_server_that_answers_late_is_asked_again(client, remote, dns):
    add_certificates(client, remote, "one.example")
    make_certificate(remote.files / "site.pem", expires_in_days=20)
    dns.failures, dns.lookups = 2, 0

    assert application.renew_due_certificates() == set()

    assert dns.lookups == 3
    assert days_left(client)[0] in (19, 20)
    assert warnings(client) == []


def test_a_name_that_does_not_exist_is_not_asked_for_again(monkeypatch):
    lookups = []

    def unknown(*args, **kwargs):
        lookups.append(args)
        raise socket.gaierror(socket.EAI_NONAME, "Name or service not known")

    monkeypatch.setattr(socket, "getaddrinfo", unknown)
    with pytest.raises(application.SshConnectError, match="could not be found"):
        application.open_ssh_socket("nowhere.example", 22)
    assert len(lookups) == 1


def test_a_dns_server_that_never_answers_is_named_as_the_problem(dns):
    dns.failures = 3
    with pytest.raises(application.SshConnectError, match="DNS server did not answer"):
        application.open_ssh_socket(HOST, 22)
    assert dns.lookups == 3


def test_a_machine_that_is_back_before_the_last_try_logs_nothing(
    client, remote, dns, quick_retries
):
    add_certificates(client, remote, "one.example", "two.example")
    make_certificate(remote.files / "site.pem", expires_in_days=20)
    # The first check and the first retry find no DNS; the second retry does.
    dns.failures = 6

    unread = application.renew_due_certificates()
    assert len(unread) == 2
    asyncio.run(application.retry_remote_checks(unread))

    assert all(days in (19, 20) for days in days_left(client))
    assert warnings(client) == []


def test_a_machine_that_stays_away_gets_one_warning_for_all_its_certificates(
    client, remote, dns, quick_retries
):
    add_certificates(client, remote, "one.example", "two.example")
    dns.failures, dns.lookups = 1000, 0

    unread = application.renew_due_certificates()
    # Tried once for the machine, not once for each certificate, and nothing logged yet.
    assert dns.lookups == 3
    assert warnings(client) == []
    asyncio.run(application.retry_remote_checks(unread))

    assert dns.lookups == 12
    [warning] = warnings(client)
    assert warning["certificate"] == "web-1"
    assert warning["message"] == "Could not read 2 certificates on this machine"
    assert "DNS server did not answer" in warning["detail"]
    assert warning["detail"].endswith("Not read: one.example, two.example")


def test_a_single_certificate_is_still_named_in_the_warning(client, remote, dns):
    add_certificates(client, remote, "one.example")
    dns.failures = 1000

    application.refresh_remote_certificates()

    [warning] = warnings(client)
    assert warning["certificate"] == "one.example"
    assert warning["message"] == "Could not read the certificate on its remote machine"


def test_only_the_certificates_that_were_not_read_are_tried_again(client, remote, dns):
    add_certificates(client, remote, "one.example", "two.example")
    everything = application.remote_certificates_to_check()
    make_certificate(remote.files / "site.pem", expires_in_days=20)

    assert application.refresh_remote_certificates({everything[0]["id"]}) == set()

    first, second = days_left(client)
    assert first in (19, 20)
    assert second in (39, 40)


def test_the_renewal_loop_retries_what_it_could_not_reach(monkeypatch):
    retried = []

    async def retry(unread):
        retried.append(unread)
        raise asyncio.CancelledError

    monkeypatch.setattr(application, "renew_due_certificates", lambda: {"one"})
    monkeypatch.setattr(application, "retry_remote_checks", retry)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(application.renewal_loop())
    assert retried == [{"one"}]
