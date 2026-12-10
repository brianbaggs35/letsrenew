"""Reaching a machine over SSH: every address its name has, and a clear word on what failed."""

import socket
import threading
import time

import app as application
import paramiko
import pytest
from fastapi import HTTPException
from test_remote import save_connection, trusted_connection
from test_ssh_connections import browse

MULTI_HOST = "machine.example"


@pytest.fixture
def blackhole():
    """An address that accepts nothing more: connecting to it just hangs, like a dropped packet."""
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(0)
    # The one place in its queue, so every later connection waits for ever.
    filler = socket.create_connection(listener.getsockname())
    yield listener.getsockname()[1]
    filler.close()
    listener.close()


@pytest.fixture
def closed_port():
    """A port nothing listens on, so connecting to it is refused at once."""
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    listener.close()
    return port


@pytest.fixture
def odd_machine():
    """Starts a listener that sends `greeting` (maybe nothing), then hangs up if told to."""
    listeners: list[socket.socket] = []
    kept: list[socket.socket] = []

    def start(greeting: bytes = b"", hang_up: bool = False) -> int:
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(5)
        listeners.append(listener)

        def serve():
            while True:
                try:
                    connection, _ = listener.accept()
                except OSError:
                    return
                if greeting:
                    connection.sendall(greeting)
                if hang_up:
                    connection.close()
                else:
                    kept.append(connection)

        threading.Thread(target=serve, daemon=True).start()
        return listener.getsockname()[1]

    yield start
    for each in [*listeners, *kept]:
        each.close()


def resolve_to(monkeypatch, *ports, family=socket.AF_INET):
    """Makes MULTI_HOST a name with one address per port, in this order."""
    real = socket.getaddrinfo

    def addresses(host, port, *args, **kwargs):
        if host != MULTI_HOST:
            return real(host, port, *args, **kwargs)
        return [
            (family, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", each))
            for each in ports
        ]

    monkeypatch.setattr(socket, "getaddrinfo", addresses)


def trust_directly(connection_id, key):
    """Stores a host key as trusted without a login, for machines that cannot give one."""
    with application.db() as connection:
        connection.execute(
            "UPDATE remote_connections SET host_key = %s WHERE id = %s",
            (f"{key.get_name()} {key.get_base64()}", connection_id),
        )


def failure_of(client, remote, port, **overrides):
    """The detail of a failed browse of a machine at `port` whose host key is `remote`'s."""
    connection_id = save_connection(client, remote, port=port, **overrides)
    trust_directly(connection_id, remote.host_key)
    response = browse(client, connection_id)
    assert response.status_code == 502, response.text
    return response.json()["detail"]


def test_a_machine_that_refuses_is_reported_with_its_name(client, remote, closed_port):
    detail = failure_of(client, remote, closed_port)
    assert detail.startswith("SSH connection to web-1 failed: no connection to 127.0.0.1")
    assert "127.0.0.1: refused" in detail


def test_a_name_whose_first_address_goes_nowhere_still_connects_by_the_next(
    client, remote, blackhole, monkeypatch
):
    monkeypatch.setattr(application, "SSH_CONNECT_TIMEOUT", 1)
    resolve_to(monkeypatch, blackhole, remote.port)
    connection_id = trusted_connection(client, remote, host=MULTI_HOST)
    started = time.monotonic()
    response = browse(client, connection_id)
    assert response.status_code == 200, response.text
    assert time.monotonic() - started < 10


def test_every_address_that_failed_is_named(client, remote, blackhole, closed_port, monkeypatch):
    monkeypatch.setattr(application, "SSH_CONNECT_TIMEOUT", 1)
    resolve_to(monkeypatch, blackhole, closed_port)
    detail = failure_of(client, remote, remote.port, host=MULTI_HOST)
    assert detail.startswith("SSH connection to web-1 failed: no connection to machine.example")
    assert "127.0.0.1: no answer within 1 s; 127.0.0.1: refused" in detail
    assert "UseDNS" not in detail


def test_the_time_for_all_addresses_together_is_limited(
    client, remote, blackhole, closed_port, monkeypatch
):
    monkeypatch.setattr(application, "SSH_CONNECT_TOTAL_TIMEOUT", 0)
    resolve_to(monkeypatch, closed_port)
    assert "out of time" in failure_of(client, remote, remote.port, host=MULTI_HOST)


def test_an_address_that_cannot_even_be_tried_is_skipped(client, remote, monkeypatch):
    resolve_to(monkeypatch, remote.port, family=socket.AF_UNSPEC)
    # Family 0 makes no socket here; the failure is reported, not raised from deep inside.
    detail = failure_of(client, remote, remote.port, host=MULTI_HOST)
    assert "no connection to machine.example" in detail


def test_a_name_that_does_not_exist_says_so(client, remote, monkeypatch):
    def unknown(*args, **kwargs):
        raise socket.gaierror(-2, "Name or service not known")

    monkeypatch.setattr(socket, "getaddrinfo", unknown)
    detail = failure_of(client, remote, remote.port, host="nowhere.example")
    assert "the name nowhere.example could not be found (Name or service not known)" in detail


def test_a_machine_that_says_nothing_is_not_blamed_on_a_slow_login(
    client, remote, odd_machine, monkeypatch
):
    monkeypatch.setattr(application, "SSH_HANDSHAKE_TIMEOUT", 1)
    detail = failure_of(client, remote, odd_machine())
    assert "sent no SSH greeting" in detail
    assert "No existing session" not in detail
    assert "UseDNS" not in detail


def test_a_key_exchange_that_stalls_names_the_greeting_and_the_limit(
    client, remote, odd_machine, monkeypatch
):
    monkeypatch.setattr(application, "SSH_HANDSHAKE_TIMEOUT", 1)
    detail = failure_of(client, remote, odd_machine(b"SSH-2.0-Stalling\r\n"))
    assert "greeted us (SSH-2.0-Stalling) but the key exchange did not finish within 1 s" in detail
    assert "MTU" in detail


def test_a_machine_that_hangs_up_during_the_handshake_says_so(client, remote, odd_machine):
    detail = failure_of(client, remote, odd_machine(b"SSH-2.0-Hangs\r\n", hang_up=True))
    assert "SSH-2.0-Hangs" in detail
    assert "key exchange" in detail


def test_a_machine_that_closes_before_any_greeting_says_so(client, remote, odd_machine):
    detail = failure_of(client, remote, odd_machine(hang_up=True))
    assert "sent no SSH greeting" in detail


def test_a_changed_host_key_is_called_what_it_is(client, remote):
    connection_id = trusted_connection(client, remote)
    assert browse(client, connection_id).status_code == 200
    application.ssh_connections.close_all()
    remote.host_key = paramiko.ECDSAKey.generate()

    response = browse(client, connection_id)
    assert response.status_code == 502
    assert "host key is not the one that was trusted" in response.json()["detail"]
    assert "Forget host key" in response.json()["detail"]


def test_a_machine_that_cannot_be_reached_is_not_trusted_blindly(client, closed_port):
    with pytest.raises(HTTPException) as failure:
        application.fetch_host_key("127.0.0.1", closed_port)
    assert failure.value.status_code == 502
    assert f"Could not reach 127.0.0.1:{closed_port}: no connection to 127.0.0.1" in str(
        failure.value.detail
    )


def test_fetching_a_host_key_names_a_stalled_key_exchange(odd_machine, monkeypatch):
    monkeypatch.setattr(application, "SSH_HANDSHAKE_TIMEOUT", 1)
    port = odd_machine(b"SSH-2.0-Stalling\r\n")
    with pytest.raises(HTTPException) as failure:
        application.fetch_host_key("127.0.0.1", port)
    assert "key exchange did not finish" in str(failure.value.detail)
