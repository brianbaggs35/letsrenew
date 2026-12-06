import json

import app as application
import pytest
from app import db
from test_app import auth

# What a catalog field may leave visible: settings that are not keys, tokens or secrets.
VISIBLE_SETTINGS = {
    "dns_ionos_endpoint",
    "aws_default_region",
    "dns_luadns_email",
    "dns_ovh_endpoint",
    "dns_rfc2136_server",
    "dns_rfc2136_port",
    "dns_rfc2136_name",
    "dns_rfc2136_algorithm",
}


def save_provider(client, plugin="ionos", credentials=None, options=None, name="IONOS"):
    response = client.post(
        "/api/providers",
        headers=auth(),
        json={
            "name": name,
            "plugin": plugin,
            "package": f"certbot-dns-{plugin}",
            "credentials": {} if credentials is None else credentials,
            "options": {} if options is None else options,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["id"]


def update(client, provider_id, **body):
    return client.put(
        f"/api/providers/{provider_id}", headers=auth(), json={"name": "IONOS", **body}
    )


def stored_config(provider_id):
    with db() as connection:
        row = connection.execute(
            "SELECT name, config FROM providers WHERE id = %s", (provider_id,)
        ).fetchone()
    return row["name"], application.decrypt_config(row["config"])


def test_every_credential_is_hidden_as_it_is_typed_and_only_settings_stay_visible(client):
    catalog = client.get("/api/providers/catalog", headers=auth()).json()

    visible = {field["key"] for item in catalog for field in item["fields"] if not field["secret"]}
    hidden = {field["key"] for item in catalog for field in item["fields"] if field["secret"]}

    assert visible == VISIBLE_SETTINGS
    assert {
        "dns_ionos_prefix",
        "aws_access_key_id",
        "dns_dnsmadeeasy_api_key",
        "dns_gehirn_api_token",
        "dns_ovh_application_key",
        "dns_sakuracloud_api_token",
        "service_account_json",
    } <= hidden


def test_a_provider_is_listed_without_any_secret_value(client):
    provider_id = save_provider(
        client,
        credentials={
            "dns_ionos_prefix": "prefix-value",
            "dns_ionos_secret": "secret-value",
            "dns_ionos_endpoint": "https://api.example.test",
        },
        options={"propagation-seconds": "90"},
    )

    [listed] = client.get("/api/providers", headers=auth()).json()

    assert listed["id"] == provider_id
    assert listed["has_credentials"] is True
    assert listed["configured_fields"] == [
        "dns_ionos_endpoint",
        "dns_ionos_prefix",
        "dns_ionos_secret",
    ]
    assert listed["values"] == {"dns_ionos_endpoint": "https://api.example.test"}
    assert listed["options"] == {"propagation-seconds": "90"}
    text = json.dumps(listed)
    assert "prefix-value" not in text
    assert "secret-value" not in text


def test_a_provider_without_credentials_lists_none(client):
    save_provider(client, plugin="custom", credentials={"empty": ""})

    [listed] = client.get("/api/providers", headers=auth()).json()

    assert listed["has_credentials"] is False
    assert listed["configured_fields"] == []
    assert listed["values"] == {}


def test_changing_one_credential_keeps_the_rest(client):
    provider_id = save_provider(
        client,
        credentials={"dns_ionos_prefix": "old-prefix", "dns_ionos_secret": "old-secret"},
        options={"propagation-seconds": "60"},
    )

    response = update(
        client,
        provider_id,
        name="IONOS (new key)",
        credentials={
            "dns_ionos_secret": "new-secret",
            "dns_ionos_prefix": "",
        },
    )

    assert response.status_code == 200
    assert response.json() == {"status": "updated"}
    name, config = stored_config(provider_id)
    assert name == "IONOS (new key)"
    assert config["credentials"] == {
        "dns_ionos_prefix": "old-prefix",
        "dns_ionos_secret": "new-secret",
    }
    assert config["options"] == {"propagation-seconds": "60"}


def test_a_credential_can_be_added_to_a_saved_provider(client):
    provider_id = save_provider(client, credentials={"dns_ionos_secret": "kept"})

    update(client, provider_id, credentials={"dns_ionos_endpoint": "https://api.example.test"})

    _name, config = stored_config(provider_id)
    assert config["credentials"] == {
        "dns_ionos_secret": "kept",
        "dns_ionos_endpoint": "https://api.example.test",
    }


def test_options_are_replaced_when_sent_and_kept_when_not(client):
    provider_id = save_provider(client, options={"propagation-seconds": "60"})

    update(client, provider_id)
    assert stored_config(provider_id)[1]["options"] == {"propagation-seconds": "60"}

    update(client, provider_id, options={"propagation-seconds": "120"})
    assert stored_config(provider_id)[1]["options"] == {"propagation-seconds": "120"}

    update(client, provider_id, options={})
    assert stored_config(provider_id)[1]["options"] == {}


def test_the_saved_credentials_stay_encrypted_after_a_change(client):
    provider_id = save_provider(client, credentials={"dns_ionos_secret": "old-secret"})

    update(client, provider_id, credentials={"dns_ionos_secret": "brand-new-secret"})

    with db() as connection:
        raw = connection.execute(
            "SELECT config FROM providers WHERE id = %s", (provider_id,)
        ).fetchone()["config"]
    assert "brand-new-secret" not in raw
    assert "old-secret" not in raw


def test_a_changed_provider_is_used_to_issue_with_its_new_credentials(client):
    provider_id = save_provider(
        client, credentials={"dns_ionos_prefix": "p", "dns_ionos_secret": "old-secret"}
    )
    update(client, provider_id, credentials={"dns_ionos_secret": "new-secret"})
    _name, config = stored_config(provider_id)

    credential_file, _environment = application.prepare_credentials(
        provider_id, "ionos", config["credentials"]
    )
    try:
        written = credential_file.read_text()
    finally:
        credential_file.unlink()

    assert "dns_ionos_secret = new-secret\n" in written
    assert "dns_ionos_prefix = p\n" in written
    assert "old-secret" not in written


def test_a_provider_that_does_not_exist_cannot_be_changed(client):
    response = update(client, 999999)

    assert response.status_code == 404
    assert response.json()["detail"] == application.PROVIDER_NOT_FOUND


@pytest.mark.parametrize(
    "credentials",
    [{"bad key": "x"}, {"dns_ionos_secret": "line\ninjected = true"}, {"a\n": "x"}],
)
def test_a_credential_that_cannot_be_written_is_refused(client, credentials):
    provider_id = save_provider(client, credentials={"dns_ionos_secret": "kept"})

    response = update(client, provider_id, credentials=credentials)

    assert response.status_code == 422
    assert stored_config(provider_id)[1]["credentials"] == {"dns_ionos_secret": "kept"}


def test_a_service_account_json_may_span_lines(client):
    provider_id = save_provider(
        client, plugin="google", credentials={"service_account_json": "{}"}, name="Google"
    )
    document = '{\n  "type": "service_account"\n}'

    response = update(
        client, provider_id, name="Google", credentials={"service_account_json": document}
    )

    assert response.status_code == 200
    assert stored_config(provider_id)[1]["credentials"]["service_account_json"] == document


def test_a_name_cannot_be_blank_and_changing_needs_a_session(client):
    provider_id = save_provider(client)

    assert update(client, provider_id, name="").status_code == 422
    assert client.put(f"/api/providers/{provider_id}", json={"name": "x"}).status_code == 401
    assert update(client, "not-a-number").status_code == 422


def test_a_setting_that_is_shown_can_be_cleared_when_it_is_optional(client):
    provider_id = save_provider(
        client,
        credentials={
            "dns_ionos_secret": "kept",
            "dns_ionos_endpoint": "https://api.example.test",
        },
    )

    response = update(
        client,
        provider_id,
        credentials={"dns_ionos_endpoint": "", "dns_ionos_secret": "", "unknown": ""},
    )

    assert response.status_code == 200
    assert stored_config(provider_id)[1]["credentials"] == {"dns_ionos_secret": "kept"}


def test_a_required_setting_cannot_be_cleared(client):
    provider_id = save_provider(
        client,
        plugin="rfc2136",
        credentials={"dns_rfc2136_server": "ns.example.test", "dns_rfc2136_secret": "kept"},
        name="RFC 2136",
    )

    response = update(client, provider_id, name="RFC 2136", credentials={"dns_rfc2136_server": ""})

    assert response.status_code == 422
    assert response.json()["detail"] == "Server is required"
    assert stored_config(provider_id)[1]["credentials"]["dns_rfc2136_server"] == "ns.example.test"
