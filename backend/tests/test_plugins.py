"""Seeing which DNS plugins are installed, and installing one before it is needed."""

import re
import site
import subprocess
import sys
from pathlib import Path

import app as application
import pytest
from test_app import auth
from test_providers import save_provider

PATH = "/api/providers/plugins"


class Distribution:
    def __init__(self, name, version):
        self.metadata = {"Name": name}
        self.version = version


@pytest.fixture
def distributions(monkeypatch):
    """What the environment has installed, as the tests say."""
    installed = []
    monkeypatch.setattr(application.importlib.metadata, "distributions", lambda: installed)
    return installed


def test_only_dns_plugins_are_listed(client, distributions):
    save_provider(client, plugin="custom", name="Custom")
    distributions.extend(
        [
            Distribution("certbot_dns_cloudflare", "5.1.0"),
            Distribution("certbot-dns-custom", "1.0"),
            Distribution("requests", "2.0"),
        ]
    )

    response = client.get(PATH, headers=auth())

    assert response.json() == {
        "installed": {"certbot-dns-cloudflare": "5.1.0", "certbot-dns-custom": "1.0"}
    }


def test_installing_a_plugin_returns_its_version(client, distributions, monkeypatch):
    def install(package):
        distributions.append(Distribution("certbot-dns-porkbun", "0.9"))

    monkeypatch.setattr(application, "ensure_plugin", install)

    response = client.post(PATH, headers=auth(), json={"package": "Certbot_DNS_Porkbun"})

    assert response.json() == {"package": "certbot-dns-porkbun", "version": "0.9"}


@pytest.mark.parametrize(
    "package",
    ["--index-url=http://example.test", "git+https://example.test/x.git", "a b", "../x", ""],
)
def test_only_a_package_name_can_be_installed(client, monkeypatch, package):
    installs = []
    monkeypatch.setattr(application, "ensure_plugin", installs.append)

    response = client.post(PATH, headers=auth(), json={"package": package})

    assert response.status_code == 422
    assert installs == []


def test_a_failed_install_is_reported(client, monkeypatch):
    monkeypatch.setattr(
        application.subprocess,
        "run",
        lambda command, **_: subprocess.CompletedProcess(command, 1, "", "No matching package"),
    )

    response = client.post(PATH, headers=auth(), json={"package": "certbot-dns-missing"})

    assert response.status_code == 502
    assert "No matching package" in response.json()["detail"]


def test_an_install_into_a_new_folder_is_seen_at_once(monkeypatch, tmp_path):
    user_site = tmp_path / "site-packages"
    monkeypatch.setattr(site, "getusersitepackages", lambda: str(user_site))
    monkeypatch.setattr(sys, "path", list(sys.path))

    application.load_installed_packages()
    assert str(user_site) not in sys.path

    user_site.mkdir()
    application.load_installed_packages()
    assert str(user_site) in sys.path


@pytest.mark.parametrize("requirements", ["requirements", "requirements-dev"])
def test_every_pinned_package_is_locked(requirements):
    """A package missing from the lock file is missing from the image: plugins need pip there."""
    backend = Path(application.__file__).parent
    wanted = (backend / "requirements.in").read_text()
    locked = (backend / f"{requirements}.txt").read_text()
    pins = re.findall(r"^([A-Za-z0-9_.-]+)(?:\[[^\]]*\])?==(\S+)$", wanted, re.MULTILINE)
    missing = [
        name
        for name, version in pins
        if not re.search(
            rf"^{re.escape(name)}(?:\[[^\]]*\])?=={re.escape(version)} ", locked, re.MULTILINE
        )
    ]
    assert missing == []
