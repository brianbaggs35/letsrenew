"""Runs the stub remote machine on its own, for the browser tests: `python ssh_stub_server.py PORT`.

It looks like an OPNsense or Certbot machine: Let's Encrypt style certificates under
/etc/letsencrypt/live, reachable with the user and password in ssh_stub.
"""

import logging
import sys
import tempfile
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import paramiko
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from ssh_stub import RemoteMachine

DOMAIN = "mock-remote.example"


def write_certificate(live: Path) -> None:
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, DOMAIN)])
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=60))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(DOMAIN)]), critical=False)
        .sign(key, hashes.SHA256())
    )
    pem = certificate.public_bytes(serialization.Encoding.PEM)
    (live / "fullchain.pem").write_bytes(pem)
    (live / "cert.pem").write_bytes(pem)
    (live / "privkey.pem").write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )


def main(port: int) -> None:
    # The readiness check of the browser tests connects and hangs up, which paramiko logs as an error.
    logging.getLogger("paramiko").setLevel(logging.CRITICAL)
    root = Path(tempfile.mkdtemp(prefix="letsrenew-mock-remote-"))
    live = root / "etc" / "letsencrypt" / "live" / DOMAIN
    live.mkdir(parents=True)
    write_certificate(live)
    RemoteMachine(root, paramiko.ECDSAKey.generate(), port=port)
    print(f"mock remote machine on 127.0.0.1:{port}, files in {root}", flush=True)
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main(int(sys.argv[1]))
