import os
import stat
import subprocess

import app as application
import pytest
from app import db
from test_app import MISSING_ID, auth, make_certificate
from test_remote import trusted_connection

COPY_HOOK = {"name": "Copy", "kind": "copy", "directory": "/srv/tls"}


def add_hook(client, certificate_id, **hook):
    response = client.post(
        f"/api/certificates/{certificate_id}/hooks", headers=auth(), json={**COPY_HOOK, **hook}
    )
    assert response.status_code == 201, response.text
    return response.json()


def renew(client, certificate_id, monkeypatch):
    monkeypatch.setattr(
        application, "run_renewal", lambda row, force: subprocess.CompletedProcess([], 0, "", "")
    )
    response = client.post(f"/api/certificates/{certificate_id}/renew", headers=auth())
    assert response.status_code == 200, response.text
    return response.json()


def allow_commands(client, **overrides):
    settings = client.get("/api/settings", headers=auth()).json()
    response = client.put(
        "/api/settings",
        headers=auth(),
        json={**settings, "allow_remote_commands": True, **overrides},
    )
    assert response.status_code == 200


@pytest.mark.parametrize(
    "hook",
    [
        {"directory": None},
        {"kind": "symlink"},
        {"kind": "symlink", "link_target_directory": "/srv/tls/"},
        {"kind": "command", "directory": None, "command": "reload"},
        {"kind": "command", "directory": None, "remote_connection_id": 1},
        {"kind": "command", "directory": None, "remote_connection_id": 1, "command": "a\nb"},
        {"kind": "other"},
        {"directory": "relative/path"},
        {"name": ""},
    ],
)
def test_hooks_reject_incomplete_or_unsafe_definitions(client, managed, hook):
    response = client.post(
        f"/api/certificates/{managed}/hooks", headers=auth(), json={**COPY_HOOK, **hook}
    )
    assert response.status_code == 422


def test_hooks_are_listed_changed_and_removed(client, managed, deploy_dir):
    assert client.get(f"/api/certificates/{managed}/hooks", headers=auth()).json() == []
    hook = add_hook(client, managed, directory=str(deploy_dir / "site"), all_files=True)
    assert hook["kind"] == "copy"
    assert hook["all_files"] is True
    assert hook["last_status"] is None
    assert hook["remote_connection_name"] is None

    changed = client.put(
        f"/api/hooks/{hook['id']}",
        headers=auth(),
        json={
            "name": "Renamed",
            "kind": "symlink",
            "directory": str(deploy_dir / "links"),
            "link_target_directory": "/host/certs",
            "enabled": False,
        },
    )
    assert changed.status_code == 200
    assert changed.json()["name"] == "Renamed"
    assert changed.json()["link_target_directory"] == "/host/certs"
    assert changed.json()["enabled"] is False
    assert [
        item["id"]
        for item in client.get(f"/api/certificates/{managed}/hooks", headers=auth()).json()
    ] == [hook["id"]]

    removed = client.delete(f"/api/hooks/{hook['id']}", headers=auth())
    removed_again = client.delete(f"/api/hooks/{hook['id']}", headers=auth())
    assert removed.status_code == 200
    assert removed_again.status_code == 404
    missing = client.put(
        f"/api/hooks/{hook['id']}",
        headers=auth(),
        json=COPY_HOOK | {"directory": str(deploy_dir / "x")},
    )
    assert missing.status_code == 404
    assert (
        client.post(
            f"/api/certificates/{managed}/hooks/{hook['id']}/run", headers=auth()
        ).status_code
        == 404
    )


def test_hooks_belong_to_managed_certificates_and_are_limited(client, managed, deploy_dir):
    assert client.get(f"/api/certificates/{MISSING_ID}/hooks", headers=auth()).status_code == 404
    missing = client.post(f"/api/certificates/{MISSING_ID}/hooks", headers=auth(), json=COPY_HOOK)
    assert missing.status_code == 404

    for number in range(application.MAX_HOOKS_PER_CERTIFICATE):
        add_hook(client, managed, name=f"Hook {number}", directory=str(deploy_dir / str(number)))
    too_many = client.post(
        f"/api/certificates/{managed}/hooks",
        headers=auth(),
        json=COPY_HOOK | {"directory": str(deploy_dir)},
    )
    assert too_many.status_code == 409

    client.delete(f"/api/certificates/{managed}", headers=auth())
    with db() as connection:
        left = connection.execute("SELECT COUNT(*) AS total FROM hook_assignments").fetchone()
        kept = connection.execute("SELECT COUNT(*) AS total FROM deploy_hooks").fetchone()
    # The hooks stay for other certificates to use; none of them is used by this one any more.
    assert left["total"] == 0
    assert kept["total"] == application.MAX_HOOKS_PER_CERTIFICATE


def test_a_local_hook_must_stay_inside_the_deployment_directory(
    client, managed, deploy_dir, tmp_path
):
    outside = client.post(
        f"/api/certificates/{managed}/hooks",
        headers=auth(),
        json=COPY_HOOK | {"directory": "/etc/ssl"},
    )
    assert outside.status_code == 422
    assert "deployment directory" in outside.json()["detail"]
    traversal = client.post(
        f"/api/certificates/{managed}/hooks",
        headers=auth(),
        json=COPY_HOOK | {"directory": f"{deploy_dir}/../escape"},
    )
    assert traversal.status_code == 422

    (deploy_dir / "escape-link").symlink_to(tmp_path, target_is_directory=True)
    through_link = client.post(
        f"/api/certificates/{managed}/hooks",
        headers=auth(),
        json=COPY_HOOK | {"directory": str(deploy_dir / "escape-link" / "x")},
    )
    assert through_link.status_code == 422

    inside = client.post(
        f"/api/certificates/{managed}/hooks",
        headers=auth(),
        json=COPY_HOOK | {"directory": str(deploy_dir / "new" / "dir")},
    )
    assert inside.status_code == 201


def test_the_deployment_directory_must_be_mounted(client, managed, monkeypatch, tmp_path):
    monkeypatch.setattr(application, "DEPLOY_DIR", tmp_path / "not-mounted")
    response = client.post(
        f"/api/certificates/{managed}/hooks", headers=auth(), json=COPY_HOOK | {"directory": "/x"}
    )
    assert response.status_code == 422
    assert "unavailable" in response.json()["detail"]


def test_a_renewal_runs_a_local_copy_hook_and_records_the_outcome(
    client, managed, deploy_dir, monkeypatch
):
    hook = add_hook(client, managed, directory=str(deploy_dir / "site"))
    outcome = renew(client, managed, monkeypatch)
    assert outcome["status"] == "renewed"
    assert outcome["hooks"] == [
        {
            "id": hook["id"],
            "name": "Copy",
            "status": "ok",
            "detail": f"Copied 2 files to {deploy_dir / 'site'}",
        }
    ]
    site = deploy_dir / "site"
    assert sorted(path.name for path in site.iterdir()) == ["fullchain.pem", "privkey.pem"]
    assert stat.S_IMODE((site / "privkey.pem").stat().st_mode) == 0o600
    [listed] = client.get(f"/api/certificates/{managed}/hooks", headers=auth()).json()
    assert listed["last_status"] == "ok"
    assert listed["last_run_at"]


def test_a_hook_can_deliver_every_certbot_file(client, managed, deploy_dir, monkeypatch):
    add_hook(client, managed, directory=str(deploy_dir / "all"), all_files=True)
    renew(client, managed, monkeypatch)
    assert sorted(path.name for path in (deploy_dir / "all").iterdir()) == [
        "cert.pem",
        "chain.pem",
        "fullchain.pem",
        "privkey.pem",
    ]


def test_a_local_symlink_hook_points_at_the_host_path_and_replaces_files(
    client, managed, deploy_dir, monkeypatch
):
    links = deploy_dir / "links"
    links.mkdir()
    (links / "fullchain.pem").write_text("an old copy")
    add_hook(
        client,
        managed,
        kind="symlink",
        directory=str(links),
        link_target_directory="/srv/letsrenew/example.com/",
    )
    outcome = renew(client, managed, monkeypatch)
    assert outcome["hooks"][0]["status"] == "ok"
    assert os.readlink(links / "fullchain.pem") == "/srv/letsrenew/example.com/fullchain.pem"
    assert os.readlink(links / "privkey.pem") == "/srv/letsrenew/example.com/privkey.pem"
    assert sorted(path.name for path in links.iterdir()) == ["fullchain.pem", "privkey.pem"]

    renew(client, managed, monkeypatch)
    assert os.readlink(links / "privkey.pem") == "/srv/letsrenew/example.com/privkey.pem"


def test_disabled_hooks_are_skipped_but_can_be_run_by_hand(
    client, managed, deploy_dir, monkeypatch
):
    hook = add_hook(client, managed, directory=str(deploy_dir / "off"), enabled=False)
    assert renew(client, managed, monkeypatch)["hooks"] == []
    assert not (deploy_dir / "off").exists()

    result = client.post(f"/api/certificates/{managed}/hooks/{hook['id']}/run", headers=auth())
    assert result.status_code == 200
    assert result.json()["status"] == "ok"
    assert (deploy_dir / "off" / "fullchain.pem").is_file()


def test_one_failing_hook_does_not_stop_the_others(client, managed, deploy_dir, monkeypatch):
    add_hook(client, managed, name="Broken", directory=str(deploy_dir / "a"))
    add_hook(client, managed, name="Fine", directory=str(deploy_dir / "b"))
    (deploy_dir / "a").write_text("a file where a directory should be")

    hooks = renew(client, managed, monkeypatch)["hooks"]
    assert [(hook["name"], hook["status"]) for hook in hooks] == [
        ("Broken", "failed"),
        ("Fine", "ok"),
    ]
    assert hooks[0]["detail"] == "The hook failed. See the server log for details."
    assert (deploy_dir / "b" / "fullchain.pem").is_file()
    stored = client.get(f"/api/certificates/{managed}/hooks", headers=auth()).json()
    assert [hook["last_status"] for hook in stored] == ["failed", "ok"]


def test_a_missing_certificate_file_is_reported_by_the_hook(client, managed, deploy_dir):
    with db() as connection:
        connection.execute("UPDATE certificates SET key_path = '/missing/privkey.pem'")
    hook = add_hook(client, managed, directory=str(deploy_dir / "x"))
    result = client.post(
        f"/api/certificates/{managed}/hooks/{hook['id']}/run", headers=auth()
    ).json()
    assert result["status"] == "failed"
    assert "Certificate file is missing" in result["detail"]


def test_a_remote_copy_hook_writes_files_over_sftp(client, managed, remote, monkeypatch):
    connection_id = trusted_connection(client, remote)
    hook = add_hook(
        client,
        managed,
        remote_connection_id=connection_id,
        directory="/etc/ssl/site",
        all_files=True,
    )
    assert hook["remote_connection_name"] == "web-1"
    assert renew(client, managed, monkeypatch)["hooks"][0]["status"] == "ok"
    target = remote.files / "etc" / "ssl" / "site"
    assert sorted(path.name for path in target.iterdir()) == [
        "cert.pem",
        "chain.pem",
        "fullchain.pem",
        "privkey.pem",
    ]
    assert (target / "chain.pem").read_text() == "chain"


def test_a_remote_symlink_hook_links_to_files_that_exist(client, managed, remote, monkeypatch):
    connection_id = trusted_connection(client, remote)
    copy = add_hook(
        client, managed, name="Stage", remote_connection_id=connection_id, directory="/srv/stage"
    )
    link = add_hook(
        client,
        managed,
        name="Link",
        kind="symlink",
        remote_connection_id=connection_id,
        directory="/etc/letsencrypt/live/managed.example",
        link_target_directory="/srv/stage",
    )

    early = client.post(
        f"/api/certificates/{managed}/hooks/{link['id']}/run", headers=auth()
    ).json()
    assert early["status"] == "failed"
    assert "does not exist on the remote machine yet" in early["detail"]

    assert (
        client.post(f"/api/certificates/{managed}/hooks/{copy['id']}/run", headers=auth()).json()[
            "status"
        ]
        == "ok"
    )
    done = client.post(f"/api/certificates/{managed}/hooks/{link['id']}/run", headers=auth()).json()
    assert done["status"] == "ok"
    linked = remote.files / "etc/letsencrypt/live/managed.example/privkey.pem"
    assert linked.is_symlink()
    assert linked.read_text() == "private key"

    renew(client, managed, monkeypatch)
    assert linked.is_symlink()
    assert linked.read_text() == "private key"


def test_a_hook_cannot_use_a_connection_that_is_missing_or_untrusted(client, managed, remote):
    missing = client.post(
        f"/api/certificates/{managed}/hooks",
        headers=auth(),
        json=COPY_HOOK | {"remote_connection_id": 99},
    )
    assert missing.status_code == 404
    from test_remote import save_connection

    untrusted = save_connection(client, remote)
    refused = client.post(
        f"/api/certificates/{managed}/hooks",
        headers=auth(),
        json=COPY_HOOK | {"remote_connection_id": untrusted},
    )
    assert refused.status_code == 409


def test_a_connection_used_by_a_hook_cannot_be_removed(client, managed, remote):
    connection_id = trusted_connection(client, remote)
    hook = add_hook(client, managed, remote_connection_id=connection_id)
    in_use = client.delete(f"/api/remote-connections/{connection_id}", headers=auth())
    assert in_use.status_code == 409
    client.delete(f"/api/hooks/{hook['id']}", headers=auth())
    removed = client.delete(f"/api/remote-connections/{connection_id}", headers=auth())
    assert removed.status_code == 200


def command_hook(connection_id, command="systemctl reload nginx"):
    return {
        "name": "Reload nginx",
        "kind": "command",
        "remote_connection_id": connection_id,
        "command": command,
    }


def test_remote_commands_need_to_be_switched_on(client, managed, remote):
    connection_id = trusted_connection(client, remote)
    refused = client.post(
        f"/api/certificates/{managed}/hooks", headers=auth(), json=command_hook(connection_id)
    )
    assert refused.status_code == 409
    assert "switched off" in refused.json()["detail"]

    allow_commands(client)
    created = client.post(
        f"/api/certificates/{managed}/hooks", headers=auth(), json=command_hook(connection_id)
    )
    assert created.status_code == 201
    assert created.json()["directory"] is None

    client.put("/api/settings", headers=auth(), json={"allow_remote_commands": False})
    result = client.post(
        f"/api/certificates/{managed}/hooks/{created.json()['id']}/run", headers=auth()
    ).json()
    assert result["status"] == "failed"
    assert "switched off" in result["detail"]
    assert remote.commands == []


def test_a_command_hook_runs_after_a_renewal_and_reports_its_output(
    client, managed, remote, monkeypatch
):
    connection_id = trusted_connection(client, remote)
    allow_commands(client, hook_timeout_seconds=20)
    client.post(
        f"/api/certificates/{managed}/hooks", headers=auth(), json=command_hook(connection_id)
    )
    [outcome] = renew(client, managed, monkeypatch)["hooks"]
    assert outcome["status"] == "ok"
    assert outcome["detail"] == "Command finished. reloaded"
    assert remote.commands == ["systemctl reload nginx"]


def test_a_command_that_exits_with_an_error_is_a_failed_hook(client, managed, remote):
    connection_id = trusted_connection(client, remote)
    allow_commands(client)
    hook = client.post(
        f"/api/certificates/{managed}/hooks",
        headers=auth(),
        json=command_hook(connection_id, "fail now"),
    ).json()
    result = client.post(
        f"/api/certificates/{managed}/hooks/{hook['id']}/run", headers=auth()
    ).json()
    assert result["status"] == "failed"
    assert result["detail"] == "The command exited with status 1. reloaded"


def test_the_renewal_loop_runs_hooks_after_delivering(client, managed, deploy_dir, monkeypatch):
    add_hook(client, managed, directory=str(deploy_dir / "auto"))
    with db() as connection:
        connection.execute(
            "UPDATE certificates SET provider_id = NULL, cert_path = %s WHERE id = %s",
            (str(make_certificate(deploy_dir.parent / "soon.pem", expires_in_days=3)), managed),
        )
    live = deploy_dir.parent / "letsencrypt" / "live" / "managed.example"
    monkeypatch.setattr(
        application,
        "run_renewal",
        lambda row, force=False: subprocess.CompletedProcess([], 0, "", ""),
    )
    monkeypatch.setattr(application, "deliver_certificate", lambda row: None)
    ran = []
    monkeypatch.setattr(
        application, "run_deploy_hooks", lambda certificate_id: ran.append(certificate_id)
    )
    application.renew_due_certificates()
    assert [str(certificate_id) for certificate_id in ran] == [managed]
    assert live.is_dir()


def test_issuing_again_runs_the_hooks_of_the_reissued_certificate(
    client, deploy_dir, monkeypatch, tmp_path
):
    from test_app import create_provider

    provider_id = create_provider(client)
    monkeypatch.setattr(application, "ensure_plugin", lambda package: None)
    monkeypatch.setattr(application, "LE_DIR", tmp_path / "letsencrypt")

    def fake_certbot(command, **kwargs):
        live = application.LE_DIR / "live" / "again.example"
        live.mkdir(parents=True, exist_ok=True)
        make_certificate(live / "fullchain.pem")
        (live / "privkey.pem").write_text("issued key")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(application.subprocess, "run", fake_certbot)
    request = {
        "name": "again.example",
        "domains": ["again.example"],
        "email": "admin@example.test",
        "provider_id": provider_id,
    }
    assert client.post("/api/certificates/issue", headers=auth(), json=request).status_code == 202
    [certificate] = client.get("/api/certificates", headers=auth()).json()
    add_hook(client, certificate["id"], directory=str(deploy_dir / "again"))

    assert client.post("/api/certificates/issue", headers=auth(), json=request).status_code == 202
    assert (deploy_dir / "again" / "privkey.pem").read_text() == "issued key"
