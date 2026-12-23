import asyncio
import time
from concurrent.futures import ThreadPoolExecutor

import app as application
import paramiko
import pytest
from app import SshConnectionCache, ssh_connections
from fastapi import HTTPException
from test_app import auth, make_certificate
from test_remote import save_connection, trust, trusted_connection


def browse(client, connection_id, path="/"):
    return client.get(
        "/api/files/browse",
        headers=auth(),
        params={"remote_connection_id": connection_id, "path": path},
    )


def wait_until_closed(transport, seconds=5):
    """Waits until every channel on the connection is closed, which the machine confirms."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if all(channel.closed for channel in transport._channels.values()):
            return True
        time.sleep(0.02)
    return False


def logins(machine):
    return len(machine.transports)


def test_one_login_serves_every_request_to_a_machine(client, remote):
    connection_id = trusted_connection(client, remote)
    (remote.files / "home").mkdir()
    before = logins(remote)

    for _ in range(4):
        assert browse(client, connection_id).status_code == 200
    assert browse(client, connection_id, "/home").status_code == 200

    assert logins(remote) - before == 1


def test_a_dead_connection_is_replaced_instead_of_failing(client, remote):
    connection_id = trusted_connection(client, remote)
    assert browse(client, connection_id).status_code == 200
    before = logins(remote)

    for session in ssh_connections._sessions.values():
        session.client.close()

    assert browse(client, connection_id).status_code == 200
    assert logins(remote) - before == 1


def test_changing_a_connection_never_reuses_the_old_login(client, remote):
    connection_id = trusted_connection(client, remote)
    assert browse(client, connection_id).status_code == 200
    before = logins(remote)

    update = client.put(
        f"/api/remote-connections/{connection_id}",
        headers=auth(),
        json={
            "name": "web-1",
            "host": "127.0.0.1",
            "port": remote.port,
            "username": "deploy",
            "auth_method": "password",
            "password": "wrong-password",
        },
    )
    assert update.status_code == 200, update.text
    response = browse(client, connection_id)
    assert response.status_code == 502
    assert logins(remote) - before == 1


def test_testing_a_connection_always_logs_in_again(client, remote):
    connection_id = trusted_connection(client, remote)
    assert browse(client, connection_id).status_code == 200
    before = logins(remote)

    outcome = client.post(f"/api/remote-connections/{connection_id}/test", headers=auth(), json={})
    assert outcome.json()["status"] == "ok"

    assert logins(remote) - before == 1
    assert not ssh_connections._sessions


def test_a_timeout_says_so_and_the_next_request_logs_in_again(client, remote, monkeypatch):
    connection_id = trusted_connection(client, remote)
    assert browse(client, connection_id).status_code == 200
    before = logins(remote)

    def never_answers(self, path="."):
        raise TimeoutError("timed out")

    with monkeypatch.context() as patched:
        patched.setattr(paramiko.SFTPClient, "listdir_attr", never_answers)
        slow = browse(client, connection_id)
    assert slow.status_code == 502
    assert "timed out" in slow.json()["detail"]
    assert "web-1" in slow.json()["detail"]

    assert browse(client, connection_id).status_code == 200
    assert logins(remote) - before == 1


def test_a_refused_request_keeps_the_connection(client, remote):
    connection_id = trusted_connection(client, remote)
    (remote.files / "home").mkdir()
    assert browse(client, connection_id).status_code == 200
    before = logins(remote)

    assert browse(client, connection_id, "/missing").status_code == 422
    assert browse(client, connection_id, "/home").status_code == 200
    assert logins(remote) == before


def test_sftp_requests_give_up_after_the_operation_timeout(client, remote):
    connection_id = trusted_connection(client, remote)
    row = application.load_trusted_connection(connection_id)
    with application.ssh_session(row) as session:
        sftp = application.open_sftp(session)
        assert sftp.get_channel().gettimeout() == application.SSH_OPERATION_TIMEOUT
        sftp.close()


def test_the_connection_is_kept_alive(client, remote, monkeypatch):
    connection_id = trusted_connection(client, remote)
    intervals = []
    original = paramiko.Transport.set_keepalive

    def record(self, interval):
        intervals.append(interval)
        original(self, interval)

    monkeypatch.setattr(paramiko.Transport, "set_keepalive", record)
    assert browse(client, connection_id).status_code == 200
    assert intervals == [application.SSH_KEEPALIVE_SECONDS]


def test_idle_connections_are_closed_and_busy_ones_are_not(client, remote):
    connection_id = trusted_connection(client, remote)
    row = application.load_trusted_connection(connection_id)
    cache = SshConnectionCache(idle_seconds=0)
    fingerprint = application.connection_fingerprint(row)

    with cache.lease(row["id"], fingerprint, lambda: application.open_ssh_client(row)) as busy:
        cache.sweep()
        assert busy.get_transport().is_active()
    cache.sweep()
    assert not cache._sessions
    assert not busy.get_transport() or not busy.get_transport().is_active()


def test_a_replaced_connection_that_is_still_in_use_closes_when_it_is_done(client, remote):
    connection_id = trusted_connection(client, remote)
    row = application.load_trusted_connection(connection_id)
    cache = SshConnectionCache()

    def connect():
        return application.open_ssh_client(row)

    with cache.lease(row["id"], "first", connect) as first:
        with cache.lease(row["id"], "second", connect) as second:
            assert second is not first
            assert first.get_transport().is_active()
        assert second.get_transport().is_active()
    assert not first.get_transport() or not first.get_transport().is_active()
    cache.close_all()
    assert not cache._sessions


def test_close_all_closes_every_connection(client, remote):
    connection_id = trusted_connection(client, remote)
    assert browse(client, connection_id).status_code == 200
    (session,) = ssh_connections._sessions.values()

    ssh_connections.close_all()

    assert not ssh_connections._sessions
    assert not session.client.get_transport() or not session.client.get_transport().is_active()


def test_the_cleanup_loop_sweeps_on_a_schedule(monkeypatch):
    sweeps = []
    monkeypatch.setattr(application, "SSH_IDLE_SECONDS", 0.03)
    monkeypatch.setattr(ssh_connections, "sweep", lambda: sweeps.append(True))

    with pytest.raises(TimeoutError):
        asyncio.run(asyncio.wait_for(application.ssh_cleanup_loop(), 0.25))

    assert len(sweeps) >= 2


def test_two_requests_at_once_share_one_login(client, remote):
    connection_id = trusted_connection(client, remote)
    row = application.load_trusted_connection(connection_id)
    before = logins(remote)
    opened = []

    def connect():
        opened.append(application.open_ssh_client(row))
        return opened[-1]

    cache = SshConnectionCache()
    fingerprint = application.connection_fingerprint(row)

    def use(_):
        with cache.lease(row["id"], fingerprint, connect) as session:
            with session.open_sftp() as sftp:
                return sftp.normalize(".")

    with ThreadPoolExecutor(max_workers=6) as pool:
        assert list(pool.map(use, range(6)))
    cache.close_all()

    assert len(opened) == 1
    assert logins(remote) - before == 1


def test_an_untrusted_machine_is_refused_before_any_login(client, remote):
    connection_id = save_connection(client, remote)
    response = browse(client, connection_id)
    assert response.status_code == 409
    trust(client, connection_id)
    assert browse(client, connection_id).status_code == 200


def test_a_command_that_never_reports_its_status_times_out_and_frees_its_channel(client, remote):
    connection_id = trusted_connection(client, remote)
    row = application.load_trusted_connection(connection_id)

    with pytest.raises(HTTPException) as failure:
        application.run_remote_command(connection_id, "no-status", 1)
    assert failure.value.status_code == 502
    assert "timed out" in failure.value.detail

    with application.ssh_session(row) as session:
        transport = session.get_transport()
        assert transport is not None
        assert wait_until_closed(transport)


def test_a_command_closes_its_channel_when_it_finishes(client, remote):
    connection_id = trusted_connection(client, remote)
    row = application.load_trusted_connection(connection_id)

    assert application.run_remote_command(connection_id, "reload", 5) == "reloaded"
    assert application.run_remote_command(connection_id, "reload", 5) == "reloaded"

    with application.ssh_session(row) as session:
        transport = session.get_transport()
        assert transport is not None
        assert wait_until_closed(transport)


def test_a_connection_that_fails_the_liveness_probe_is_replaced(client, remote, monkeypatch):
    connection_id = trusted_connection(client, remote)
    assert browse(client, connection_id).status_code == 200
    before = logins(remote)

    def broken(self):
        raise OSError("broken pipe")

    with monkeypatch.context() as patched:
        patched.setattr(paramiko.Transport, "send_ignore", broken)
        (session,) = ssh_connections._sessions.values()
        assert not application.connection_is_alive(session.client)
    assert application.connection_is_alive(session.client)

    with monkeypatch.context() as patched:
        patched.setattr(paramiko.Transport, "send_ignore", broken)
        assert browse(client, connection_id).status_code == 200
    assert logins(remote) - before == 1


def test_closing_everything_leaves_a_connection_that_is_in_use_to_its_user(client, remote):
    connection_id = trusted_connection(client, remote)
    row = application.load_trusted_connection(connection_id)
    cache = SshConnectionCache()

    with cache.lease(row["id"], "only", lambda: application.open_ssh_client(row)) as busy:
        cache.close_all()
        assert busy.get_transport().is_active()
        # A second close must not trip over the session that was already taken out.
        cache.close_all()
    assert not busy.get_transport() or not busy.get_transport().is_active()


def test_a_failure_does_not_discard_the_connection_that_replaced_it(client, remote):
    connection_id = trusted_connection(client, remote)
    row = application.load_trusted_connection(connection_id)
    cache = SshConnectionCache()

    def connect():
        return application.open_ssh_client(row)

    leases = []

    def fail_after_being_replaced():
        with cache.lease(row["id"], "old", connect):
            with cache.lease(row["id"], "new", connect) as replacement:
                leases.append(replacement)
            raise OSError("late failure")

    with pytest.raises(OSError, match="late failure"):
        fail_after_being_replaced()
    (replacement,) = leases
    assert replacement.get_transport().is_active()
    assert cache._sessions[row["id"]].client is replacement
    cache.close_all()


def machine_has_no_open_connection(machine, seconds=5):
    """Waits until the machine itself sees every connection it accepted as closed."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if not any(transport.is_active() for transport in machine.transports):
            return True
        time.sleep(0.02)
    return False


def release(client, connection_id):
    return client.delete(f"/api/remote-connections/{connection_id}/session", headers=auth())


def test_releasing_a_machine_closes_its_connection(client, remote):
    connection_id = trusted_connection(client, remote)
    assert browse(client, connection_id).status_code == 200

    assert release(client, connection_id).json() == {"status": "closed"}

    assert not ssh_connections._sessions
    assert machine_has_no_open_connection(remote)


def test_browsing_after_a_release_logs_in_again(client, remote):
    connection_id = trusted_connection(client, remote)
    assert browse(client, connection_id).status_code == 200
    release(client, connection_id)
    before = logins(remote)

    assert browse(client, connection_id).status_code == 200

    assert logins(remote) - before == 1


def test_releasing_a_machine_with_no_connection_does_nothing(client, remote):
    assert release(client, 404).status_code == 200


def test_a_release_while_in_use_closes_once_the_request_is_done(client, remote):
    connection_id = trusted_connection(client, remote)
    row = application.load_trusted_connection(connection_id)

    with application.ssh_session(row) as busy:
        ssh_connections.release(connection_id)
        assert busy.get_transport().is_active()

    assert not ssh_connections._sessions
    assert machine_has_no_open_connection(remote)


def test_a_release_during_the_login_keeps_nothing(client, remote):
    connection_id = trusted_connection(client, remote)
    row = application.load_trusted_connection(connection_id)
    cache = SshConnectionCache()

    def connect():
        session = application.open_ssh_client(row)
        # The window that asked for this login was closed while it was still logging in.
        cache.release(connection_id)
        return session

    with cache.lease(connection_id, "only", connect) as session:
        assert session.get_transport().is_active()

    assert not cache._sessions
    assert machine_has_no_open_connection(remote)


def test_tracking_a_certificate_leaves_no_connection_open(client, remote, tmp_path):
    connection_id = trusted_connection(client, remote)
    certificate = make_certificate(tmp_path / "remote.pem")
    (remote.files / "fullchain.pem").write_bytes(certificate.read_bytes())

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

    assert response.status_code == 200, response.text
    assert machine_has_no_open_connection(remote)


def test_a_refused_one_off_request_leaves_no_connection_open(client, remote):
    connection_id = trusted_connection(client, remote)

    response = client.post(
        "/api/certificates/inspect",
        headers=auth(),
        json={
            "location": "remote",
            "remote_connection_id": connection_id,
            "cert_path": "/missing.pem",
        },
    )

    assert response.status_code == 422
    assert machine_has_no_open_connection(remote)


def test_the_renewal_check_leaves_no_connection_open(client, remote):
    connection_id = trusted_connection(client, remote)
    assert browse(client, connection_id).status_code == 200

    application.renew_due_certificates()

    assert machine_has_no_open_connection(remote)


@pytest.mark.parametrize("change", ["delete", "forget_host_key", "update"])
def test_changing_a_connection_closes_it(client, remote, change):
    connection_id = trusted_connection(client, remote)
    assert browse(client, connection_id).status_code == 200
    path = f"/api/remote-connections/{connection_id}"
    body = {
        "name": "web-1",
        "host": "127.0.0.1",
        "port": remote.port,
        "username": "deploy",
        "auth_method": "password",
    }
    requests = {
        "delete": lambda: client.delete(path, headers=auth()),
        "forget_host_key": lambda: client.delete(f"{path}/host-key", headers=auth()),
        "update": lambda: client.put(path, headers=auth(), json=body),
    }

    response = requests[change]()

    assert response.status_code == 200, response.text
    assert machine_has_no_open_connection(remote)
