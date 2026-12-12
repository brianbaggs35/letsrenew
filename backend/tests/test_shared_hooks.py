"""Hooks are shared: one hook can serve any number of managed certificates."""

import subprocess

import app as application
import pytest
from app import db
from test_app import MISSING_ID, auth, insert_certificate, make_certificate
from test_deployment import COPY_HOOK, add_hook


@pytest.fixture
def other(client, tmp_path):
    """A second managed certificate with its files."""
    live = tmp_path / "letsencrypt" / "live" / "other.example"
    live.mkdir(parents=True)
    make_certificate(live / "fullchain.pem")
    (live / "privkey.pem").write_text("private key")
    return insert_certificate(
        name="other.example",
        cert_path=str(live / "fullchain.pem"),
        key_path=str(live / "privkey.pem"),
    )


def create(client, **body):
    response = client.post("/api/hooks", headers=auth(), json={**COPY_HOOK, **body})
    assert response.status_code == 201, response.text
    return response.json()


def users(client, hook_id):
    hooks = client.get("/api/hooks", headers=auth()).json()
    return sorted(
        item["name"] for hook in hooks if hook["id"] == hook_id for item in hook["certificates"]
    )


def test_a_hook_can_be_created_for_several_certificates_at_once(client, managed, other, deploy_dir):
    hook = create(client, directory=str(deploy_dir / "shared"), certificate_ids=[managed, other])
    assert [item["name"] for item in hook["certificates"]] == ["managed.example", "other.example"]
    for certificate_id in (managed, other):
        listed = client.get(f"/api/certificates/{certificate_id}/hooks", headers=auth()).json()
        assert [item["id"] for item in listed] == [hook["id"]]
        assert listed[0]["certificate_id"] == certificate_id
        assert listed[0]["last_status"] is None
        assert listed[0]["other_certificates"] == 1


def test_a_hook_can_be_created_for_no_certificate_yet(client, managed, deploy_dir):
    hook = create(client, directory=str(deploy_dir / "later"))
    assert hook["certificates"] == []
    assert client.get(f"/api/certificates/{managed}/hooks", headers=auth()).json() == []
    assert [item["id"] for item in client.get("/api/hooks", headers=auth()).json()] == [hook["id"]]


def test_the_list_is_sorted_by_name_and_names_what_uses_each_hook(client, managed, deploy_dir):
    create(client, name="beta", directory=str(deploy_dir / "b"), certificate_ids=[managed])
    create(client, name="Alpha", directory=str(deploy_dir / "a"))
    hooks = client.get("/api/hooks", headers=auth()).json()
    assert [hook["name"] for hook in hooks] == ["Alpha", "beta"]
    assert [hook["certificates"] for hook in hooks] == [
        [],
        [{"id": managed, "name": "managed.example"}],
    ]


def test_certificates_are_chosen_for_a_hook_and_unchosen_again(client, managed, other, deploy_dir):
    hook = create(client, directory=str(deploy_dir / "x"), certificate_ids=[managed])
    url = f"/api/hooks/{hook['id']}/certificates"

    both = client.put(url, headers=auth(), json={"certificate_ids": [other, managed, other]})
    assert both.status_code == 200, both.text
    assert users(client, hook["id"]) == ["managed.example", "other.example"]

    only_other = client.put(url, headers=auth(), json={"certificate_ids": [other]})
    assert only_other.json()["certificates"] == [{"id": other, "name": "other.example"}]
    assert client.get(f"/api/certificates/{managed}/hooks", headers=auth()).json() == []

    none = client.put(url, headers=auth(), json={"certificate_ids": []})
    assert none.json()["certificates"] == []


def test_choosing_certificates_needs_the_hook_and_managed_certificates(client, managed, deploy_dir):
    hook = create(client, directory=str(deploy_dir / "x"))
    url = f"/api/hooks/{hook['id']}/certificates"
    assert (
        client.put(url, headers=auth(), json={"certificate_ids": [MISSING_ID]}).status_code == 404
    )
    missing_hook = client.put(
        "/api/hooks/9999/certificates", headers=auth(), json={"certificate_ids": [managed]}
    )
    assert missing_hook.status_code == 404
    with db() as connection:
        connection.execute("UPDATE certificates SET managed = FALSE")
    tracked = client.put(url, headers=auth(), json={"certificate_ids": [managed]})
    assert tracked.status_code == 404
    created = client.post(
        "/api/hooks",
        headers=auth(),
        json={**COPY_HOOK, "directory": str(deploy_dir), "certificate_ids": [MISSING_ID]},
    )
    assert created.status_code == 404
    # Nothing was saved by the refused request.
    assert [item["id"] for item in client.get("/api/hooks", headers=auth()).json()] == [hook["id"]]


def test_a_certificate_can_start_and_stop_using_an_existing_hook(
    client, managed, other, deploy_dir
):
    hook = add_hook(client, managed, directory=str(deploy_dir / "x"))
    use = f"/api/certificates/{other}/hooks/{hook['id']}"

    joined = client.put(use, headers=auth())
    assert joined.status_code == 200, joined.text
    assert joined.json()["certificate_id"] == other
    again = client.put(use, headers=auth())  # already using it
    assert again.status_code == 200
    assert users(client, hook["id"]) == ["managed.example", "other.example"]

    removed = client.delete(use, headers=auth())
    removed_again = client.delete(use, headers=auth())
    assert removed.json() == {"status": "removed"}
    assert removed_again.status_code == 404
    assert users(client, hook["id"]) == ["managed.example"]

    unknown = client.put(f"/api/certificates/{other}/hooks/9999", headers=auth())
    assert unknown.status_code == 404
    gone = client.put(f"/api/certificates/{MISSING_ID}/hooks/{hook['id']}", headers=auth())
    assert gone.status_code == 404


def test_changing_a_hook_changes_it_for_every_certificate(client, managed, other, deploy_dir):
    hook = create(client, directory=str(deploy_dir / "x"), certificate_ids=[managed, other])
    changed = client.put(
        f"/api/hooks/{hook['id']}",
        headers=auth(),
        json=COPY_HOOK | {"name": "Renamed", "directory": str(deploy_dir / "y")},
    )
    assert changed.status_code == 200
    assert [item["name"] for item in changed.json()["certificates"]] == [
        "managed.example",
        "other.example",
    ]
    for certificate_id in (managed, other):
        [listed] = client.get(f"/api/certificates/{certificate_id}/hooks", headers=auth()).json()
        assert (listed["name"], listed["directory"]) == ("Renamed", str(deploy_dir / "y"))


def test_deleting_a_hook_removes_it_from_every_certificate(client, managed, other, deploy_dir):
    hook = create(client, directory=str(deploy_dir / "x"), certificate_ids=[managed, other])
    deleted = client.delete(f"/api/hooks/{hook['id']}", headers=auth())
    assert deleted.status_code == 200
    for certificate_id in (managed, other):
        assert client.get(f"/api/certificates/{certificate_id}/hooks", headers=auth()).json() == []


def test_a_shared_hook_runs_for_each_certificate_and_remembers_each_outcome(
    client, managed, other, deploy_dir, monkeypatch
):
    hook = create(client, directory=str(deploy_dir / "shared"), certificate_ids=[managed, other])
    with db() as connection:
        connection.execute(
            "UPDATE certificates SET key_path = '/missing/privkey.pem' WHERE id = %s", (other,)
        )
    monkeypatch.setattr(
        application, "run_renewal", lambda row, force: subprocess.CompletedProcess([], 0, "", "")
    )

    renewed = client.post(f"/api/certificates/{managed}/renew", headers=auth())
    assert renewed.json()["hooks"] == [
        {
            "id": hook["id"],
            "name": "Copy",
            "status": "ok",
            "detail": "Copied 2 files to " + str(deploy_dir / "shared"),
        }
    ]
    failed = client.post(f"/api/certificates/{other}/hooks/{hook['id']}/run", headers=auth())
    assert failed.json()["status"] == "failed"

    status = {
        certificate_id: client.get(
            f"/api/certificates/{certificate_id}/hooks", headers=auth()
        ).json()[0]["last_status"]
        for certificate_id in (managed, other)
    }
    assert status == {managed: "ok", other: "failed"}


def test_running_needs_the_certificate_to_use_the_hook(client, managed, other, deploy_dir):
    hook = add_hook(client, managed, directory=str(deploy_dir / "x"))
    assert (
        client.post(f"/api/certificates/{other}/hooks/{hook['id']}/run", headers=auth()).status_code
        == 404
    )


def test_a_certificate_has_at_most_twenty_hooks_however_they_are_added(
    client, managed, other, deploy_dir
):
    for number in range(application.MAX_HOOKS_PER_CERTIFICATE):
        create(
            client,
            name=f"Hook {number}",
            directory=str(deploy_dir / str(number)),
            certificate_ids=[managed],
        )
    extra = create(client, name="Extra", directory=str(deploy_dir / "extra"))

    assert (
        client.put(f"/api/certificates/{managed}/hooks/{extra['id']}", headers=auth()).status_code
        == 409
    )
    many = client.put(
        f"/api/hooks/{extra['id']}/certificates",
        headers=auth(),
        json={"certificate_ids": [other, managed]},
    )
    assert many.status_code == 409
    assert users(client, extra["id"]) == []
    refused = client.post(
        "/api/hooks",
        headers=auth(),
        json={**COPY_HOOK, "directory": str(deploy_dir), "certificate_ids": [managed]},
    )
    assert refused.status_code == 409
    assert (
        len(client.get("/api/hooks", headers=auth()).json())
        == application.MAX_HOOKS_PER_CERTIFICATE + 1
    )

    # A certificate that already has a hook can keep it when the list is saved again.
    first = client.get(f"/api/certificates/{managed}/hooks", headers=auth()).json()[0]
    again = client.put(
        f"/api/hooks/{first['id']}/certificates",
        headers=auth(),
        json={"certificate_ids": [managed]},
    )
    assert again.status_code == 200
