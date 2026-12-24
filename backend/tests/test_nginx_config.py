import re
import uuid
from pathlib import Path

import pytest

CONFIG = Path(__file__).resolve().parents[2] / "docker/nginx/letsrenew.conf"
LONG_TIMEOUT = "1830s"


def location_blocks() -> list[tuple[str, str]]:
    """The `location` rules of the site, as (pattern, body) in the order they are written."""
    blocks = re.findall(r'location\s+(?:~\s+|=\s+)?("[^"]*"|\S+)\s*\{([^}]*)\}', CONFIG.read_text())
    return [(pattern.strip('"'), body) for pattern, body in blocks]


def long_timeout_pattern() -> re.Pattern[str]:
    for pattern, body in location_blocks():
        if f"proxy_read_timeout {LONG_TIMEOUT};" in body:
            return re.compile(pattern)
    raise AssertionError("No location gives issuing and renewing the long timeout")


@pytest.mark.parametrize(
    "path",
    [
        "/api/automations",
        "/api/certificates/issue",
        "/api/certificates/renew-many",
        f"/api/certificates/{uuid.uuid4()}/renew",
    ],
)
def test_issuing_and_renewing_wait_as_long_as_certbot_may(path):
    assert long_timeout_pattern().match(path)


@pytest.mark.parametrize(
    "path",
    [
        "/api/certificates",
        "/api/certificates/not-a-uuid/renew",
        f"/api/certificates/{uuid.uuid4()}",
        f"/api/certificates/{uuid.uuid4()}/renew/extra",
        f"/api/certificates/{uuid.uuid4()}/check",
    ],
)
def test_other_requests_keep_the_short_timeout(path):
    assert not long_timeout_pattern().match(path)


def remote_timeout_pattern() -> re.Pattern[str]:
    for pattern, body in location_blocks():
        if "proxy_read_timeout 240s;" in body:
            return re.compile(pattern)
    raise AssertionError("No location gives the remote requests a longer timeout")


@pytest.mark.parametrize(
    "path",
    [
        "/api/files/browse",
        "/api/certificates/browse",
        "/api/certificates/discover",
        "/api/certificates/inspect",
        "/api/certificates/import",
        "/api/certificates/import-many",
        f"/api/certificates/{uuid.uuid4()}/check",
        "/api/certificates/00000000-0000-4000-8000-000000000000/hooks/7/run",
        "/api/remote-connections/3/test",
    ],
)
def test_requests_that_log_in_over_ssh_wait_longer(path):
    assert remote_timeout_pattern().match(path)
    assert not long_timeout_pattern().match(path)


def test_a_pattern_with_braces_is_quoted():
    """nginx reads an unquoted `{` as the start of a block and refuses to start."""
    for line in CONFIG.read_text().splitlines():
        if line.strip().startswith("location") and "{" in line.split("{", 1)[1]:
            assert '"' in line
