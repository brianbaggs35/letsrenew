from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import Mock

import app as application
import pytest
from test_app import auth, insert_certificate, make_certificate

SLUGS = ["letsrenew", "api", "postgresql", "nginx", "python", "certbot"]


def component(client, slug):
    response = client.get(f"/api/status/{slug}", headers=auth())
    assert response.status_code == 200, response.text
    return response.json()


def facts(client, slug):
    return {item["label"]: item["value"] for item in component(client, slug)["facts"]}


def test_status_needs_a_session(client):
    assert client.get("/api/status/python").status_code == 401


def test_the_status_list_names_each_component_by_a_slug(client):
    report = client.get("/api/status", headers=auth()).json()

    assert [item["slug"] for item in report["components"]] == SLUGS


@pytest.mark.parametrize("slug", SLUGS)
def test_every_component_explains_itself_and_lists_facts(client, slug):
    report = component(client, slug)

    assert report["slug"] == slug
    assert report["status"] in {"operational", "degraded", "down", "unavailable"}
    assert report["about"]
    assert report["checked_at"]
    assert report["facts"]
    assert all(item["label"] for item in report["facts"])


def test_an_unknown_component_is_not_found(client):
    response = client.get("/api/status/redis", headers=auth())

    assert response.status_code == 404
    assert response.json()["detail"] == "Status component not found"


def test_the_application_counts_what_it_tracks(client):
    insert_certificate(name="one.example")
    insert_certificate(name="two.example")
    with application.db() as connection:
        connection.execute(
            "UPDATE renewal_automations SET enabled = FALSE WHERE id IN "
            "(SELECT id FROM renewal_automations LIMIT 1)"
        )

    values = facts(client, "letsrenew")

    assert values["Tracked certificates"] == "2"
    assert values["Managed certificates"] == "2"
    assert values["Active renewal automations"] == "1"
    assert values["Renews when"] == f"{application.RENEW_BEFORE_DAYS} days or fewer are left"
    assert values["Data directory"] == str(application.DATA_DIR)
    assert values["Running since"].endswith("UTC")
    assert values["Renewal checks"] == "Every 6 hours"


def test_the_application_still_answers_when_the_database_is_away(client, monkeypatch):
    monkeypatch.setattr(
        application, "db", Mock(side_effect=application.psycopg.OperationalError("away"))
    )

    values = {item["label"]: item["value"] for item in application.letsrenew_facts()}

    assert values["Certificates"] == "Unavailable"
    assert "Tracked certificates" not in values


def test_the_api_lists_the_versions_of_what_it_is_built_on(client):
    values = facts(client, "api")

    assert values["fastapi"]
    assert values["paramiko"]
    assert "Session token" in values["Authentication"]


def test_a_missing_package_has_no_version(client, monkeypatch):
    def installed(name):
        if name == "uvicorn":
            raise application.importlib.metadata.PackageNotFoundError(name)
        return "1.2.3"

    monkeypatch.setattr(application.importlib.metadata, "version", installed)

    values = facts(client, "api")

    assert values["uvicorn"] is None
    assert values["fastapi"] == "1.2.3"


def test_the_database_reports_its_size_and_what_it_stores(client):
    insert_certificate(name="stored.example")

    values = facts(client, "postgresql")

    assert values["Database"] == "letsrenew"
    assert values["Size"]
    assert int(values["Open connections"]) >= 1
    assert values["Server running since"].endswith("UTC")
    assert values["Certificates stored"] == "1"
    assert values["Renewal automations stored"] == "1"
    assert values["DNS providers stored"] == "0"
    assert set(values) >= {
        "Deployment hooks stored",
        "Remote connections stored",
        "Log events stored",
    }


def test_the_database_facts_say_so_when_the_database_is_away(client, monkeypatch):
    monkeypatch.setattr(
        application, "db", Mock(side_effect=application.psycopg.OperationalError("away"))
    )

    assert application.postgresql_facts() == [{"label": "Database", "value": "Unavailable"}]


def test_the_database_facts_skip_a_count_that_could_not_be_read(client, monkeypatch):
    @contextmanager
    def odd_database():
        answers = iter(
            [
                {
                    "name": "letsrenew",
                    "size": "8 MB",
                    "connections": 2,
                    "started": application.datetime.now(application.UTC),
                },
                *([None] * len(application.DATABASE_COUNTS)),
            ]
        )
        yield SimpleNamespace(execute=lambda *_args: Mock(fetchone=lambda: next(answers)))

    monkeypatch.setattr(application, "db", odd_database)

    values = {item["label"]: item["value"] for item in application.postgresql_facts()}

    assert values["Database"] == "letsrenew"
    assert values["Certificates stored"] is None


def test_nginx_says_which_certificate_it_serves(client, tmp_path, monkeypatch):
    monkeypatch.setattr(application, "APP_TLS_DIR", tmp_path)
    monkeypatch.setenv("LETSRENEW_SERVER_NAME", "renew.example.com")

    waiting = facts(client, "nginx")
    make_certificate(tmp_path / "fullchain.pem")
    serving = facts(client, "nginx")

    assert waiting["Server name"] == "renew.example.com"
    assert waiting["HTTPS certificate"].startswith("A self-signed certificate")
    assert serving["HTTPS certificate"].startswith("Issued by ")
    assert "expires 20" in serving["HTTPS certificate"]
    assert serving["Certificate directory"] == str(tmp_path)


def test_nginx_shows_its_process_id_when_it_is_running(client, monkeypatch):
    original = application.Path.read_text

    def pid_file(path, *args, **kwargs):
        if str(path) == "/run/nginx/nginx.pid":
            return "4321\n"
        return original(path, *args, **kwargs)

    monkeypatch.setattr(application.Path, "read_text", pid_file)

    assert facts(client, "nginx")["Process ID"] == "4321"


def test_python_describes_its_runtime(client):
    values = facts(client, "python")

    assert values["Implementation"] == "CPython"
    assert values["Executable"]
    assert int(values["Installed packages"]) > 10


def test_certbot_lists_its_dns_plugins_and_the_environment(client, monkeypatch):
    plugins = [
        SimpleNamespace(metadata={"Name": "certbot-dns-ionos"}, version="1.2.3"),
        SimpleNamespace(metadata={"Name": "Certbot-DNS-Cloudflare"}, version="4.5.6"),
        SimpleNamespace(metadata={"Name": "fastapi"}, version="0.1"),
    ]
    monkeypatch.setattr(application.importlib.metadata, "distributions", lambda: plugins)

    production = facts(client, "certbot")
    client.put(
        "/api/settings",
        headers=auth(),
        json={**client.get("/api/settings", headers=auth()).json(), "acme_staging": True},
    )
    staging = facts(client, "certbot")

    assert production["Let's Encrypt"] == "Production"
    assert staging["Let's Encrypt"].startswith("Staging")
    assert production["DNS plugins"] == "Certbot-DNS-Cloudflare 4.5.6, certbot-dns-ionos 1.2.3"
    assert production["State directory"] == str(application.LE_DIR)


def test_certbot_has_no_plugins_until_one_is_installed(client, monkeypatch):
    monkeypatch.setattr(application.importlib.metadata, "distributions", lambda: [])

    assert facts(client, "certbot")["DNS plugins"] == "None installed yet"


def test_certbot_facts_say_so_when_the_settings_cannot_be_read(client, monkeypatch):
    monkeypatch.setattr(
        application, "db", Mock(side_effect=application.psycopg.OperationalError("away"))
    )

    values = {item["label"]: item["value"] for item in application.certbot_facts()}

    assert values["Let's Encrypt"] == "Unavailable"


@pytest.mark.parametrize(
    ("seconds", "text"),
    [
        (5, "Less than a minute"),
        (61, "1 minute"),
        (3 * 3600 + 120, "3 hours, 2 minutes"),
        (90000, "1 day, 1 hour"),
        (3 * 86400 + 4 * 3600 + 5 * 60, "3 days, 4 hours"),
    ],
)
def test_a_duration_shows_its_two_largest_units(seconds, text):
    assert application.duration_text(seconds) == text
