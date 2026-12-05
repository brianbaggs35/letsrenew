# LetsRenew

LetsRenew is a single-container certificate manager with a Vue/TypeScript web UI and a Python API. It monitors imported PEM certificates, issues Let's Encrypt certificates using DNS-01 plugins, renews managed certificates when they are within 30 days of expiration, and deploys the renewed `fullchain.pem` and `privkey.pem`.

## Run it

Requirements: Docker Compose v2, Make, and Python 3 for generating the first-run secrets. Everything runs in one image: nginx (HTTPS), the Python API with the web app, and PostgreSQL 18, which the API reaches over a UNIX socket (it listens on no network address).

```sh
make up
```

On the first run, `make up` creates a private `.env` file and prints the generated admin password. It bootstraps the single admin account; the password is stored in PostgreSQL as a salted hash. You can change it and register passkeys under Settings → Profile. Keep the `APP_ENCRYPTION_KEY` in `.env` backed up: losing it makes saved DNS and SSH credentials unreadable. Open [https://localhost:8443](https://localhost:8443) and sign in. The first certificate is self-signed (your browser will warn) until you issue one for Let's Renew itself, see below.

```sh
make stop   # stop the container; preserve all data
make start  # start the existing container
make up     # rebuild the image and apply updates
make down   # remove the container and network; preserve ./data, .env and the database volume
make logs   # follow container logs
```

Settings in `.env` (all optional):

| Variable | Default | Meaning |
| --- | --- | --- |
| `LETSRENEW_SERVER_NAME` | `localhost` | The name browsers use; the certificate served for Let's Renew must be for it. |
| `LETSRENEW_BIND` | `127.0.0.1` | The host address the ports are published on. Use `0.0.0.0` to reach it from other computers. |
| `LETSRENEW_HTTPS_PORT`, `LETSRENEW_HTTP_PORT` | `8443`, `8080` | The host ports. Plain HTTP only redirects to HTTPS. Use `443` and `80` to serve on the standard ports. |

If another service already uses a port, add a line such as `LETSRENEW_HTTPS_PORT=4433` to `.env`, then run `make up` again. `make up` prints the address with the port from `.env`, and the HTTP redirect uses it too.

The container starts as root only to prepare its volumes; nginx workers, PostgreSQL and the API each run as their own unprivileged user, and the API runs as the UID/GID that runs `make up`, so a host Let's Encrypt directory can be shared with it. The database lives in the `letsrenew-db` Docker volume; everything else is in `./data`.

### HTTPS for Let's Renew itself

Issue a certificate for `LETSRENEW_SERVER_NAME` in the web app (DNS provider first) and tick **Use this certificate for Let's Renew's own HTTPS**. The app deploys it to `/data/tls/active` and, within 30 seconds, the container checks it (not expired, for the server name, matches its key) and makes nginx load it without a restart. Renewals are picked up the same way. A certificate that fails the checks is refused and the one being served stays; the reason is in `make logs`. Plain HTTP is not used for the challenge (DNS-01 only), so port 80 is not needed.

### Upgrading from 1.0.0

Version 1.0.0 stored its data in SQLite at `./data/letsrenew.sqlite3`. The first start of this version copies those providers and certificates into PostgreSQL once (credentials stay encrypted with the same `APP_ENCRYPTION_KEY`) and renames the file to `letsrenew.sqlite3.migrated`, which you can keep as a backup. The web port changed from `http://localhost:8000` to `https://localhost:8443`.

## Certificates and DNS plugins

* **Certificates page:** every certificate is listed with its type (local or remote), issue date, expiry and renewal mode, and can be searched, filtered by type, status (valid, expiring soon, expired, unavailable) and renewal, and sorted. Open one for its validity, files, renewal settings and domains; "New certificate" adds one.
* **Import for monitoring:** mount certificate files into `/certificates` (the default host directory is `./data/certificates`), then provide the in-container certificate and optional private-key paths in the UI. Import paths must resolve inside this mounted directory; certificate symlinks are supported when their targets remain inside it. Imported certificates are monitored only; the app does not take over their existing renewal process.
* **Issue and auto-renew:** configure a DNS provider, then request a certificate. Renewal checks run every six hours. The deployment directory defaults to `/deploy` (host directory `./data/deploy`); output filenames are `fullchain.pem` and `privkey.pem`.
* **Renewal automations:** issue a new managed certificate from Automations, or enable scheduling for an existing managed certificate from its detail page. The shared scheduler checks every six hours and renews enabled automations when they reach the configured renewal window. Pause/resume or remove an automation on the Automations page; removing one stops scheduled renewal but leaves the certificate and its files tracked, and manual renewal remains available. Each automation can have one optional local or remote copy destination, used after issuance and each successful renewal. Imported certificates are monitor-only until issued as managed certificates.
* **Use host Let's Encrypt files:** set `CERTIFICATES_HOST_PATH=/etc/letsencrypt` in `.env` to mount the host's full Certbot directory read/write at `/certificates`. The full directory is needed because files under `live/` are symlinks into `archive/`. Use container paths such as `/certificates/live/example.com/fullchain.pem` to import; set an issued certificate's deployment directory to `/certificates/live/example.com` to replace the linked files on renewal while preserving their symlinks.
* **Grant file permissions:** the container runs with the UID/GID of the user who runs `make up`. To permit it to read and update one existing Certbot lineage without changing ownership of all host certificates, grant that UID access to just the lineage's `live` and `archive` directories (requires `acl`): `sudo setfacl -R -m "u:$(id -u):rwX" /etc/letsencrypt/live/example.com /etc/letsencrypt/archive/example.com` and `sudo setfacl -R -d -m "u:$(id -u):rwX" /etc/letsencrypt/live/example.com /etc/letsencrypt/archive/example.com`. These files contain private keys; only grant access to lineages the app should manage. If your host paths differ, set `CERTIFICATES_HOST_PATH` and `DEPLOY_HOST_PATH` in `.env`; they are mounted at `/certificates` and `/deploy`, respectively.
* **Settings:** under Settings, save the Let's Encrypt account email (used when issuing), choose how many days before expiry managed certificates renew (the `RENEW_BEFORE_DAYS` variable is the starting value), and switch on Let's Encrypt's staging environment to try things with untrusted test certificates.
* **Profile:** change the admin password and register or remove passkeys for passwordless sign-in. Password changes revoke other active sessions. Passkeys use the browser's built-in WebAuthn support and require HTTPS.
* **DNS plugins:** IONOS, Amazon Route 53, Cloudflare and other common Certbot DNS plugins are set up with a form that asks for that provider's own keys; Route 53 uses the standard AWS access key variables and Google Cloud DNS a service account JSON. For other Certbot DNS plugins, choose "Another Certbot DNS plugin" and give its PyPI package name and Certbot plugin identifier.
* **Local and remote certificates:** a *local* certificate is a file on the machine that runs Let's Renew; the optional "copy to directory" receives the renewed files. A *remote* certificate belongs to another machine: Let's Renew issues and renews it, then copies `fullchain.pem` and `privkey.pem` into a directory you choose on that machine, every time it is issued or renewed. You can also add a certificate that already sits on a remote machine; its expiry is read over SFTP and re-checked every six hours.
* **Remote connections:** under Settings, save the SSH details (host, port, user, and a private key, a key file or a password) of the machines that certificates live on or are copied to. Their secrets are encrypted like DNS credentials and are never shown again. Files travel over SFTP, which uses the same encrypted SSH connection as a login (the successor to `scp`, with no shell involved), through [Paramiko](https://www.paramiko.org). Each file is written under a temporary name with its final permissions (`0600` for the private key) and then renamed into place. Use "Test connection" first: the first time, it shows the machine's host key fingerprint, which you compare with the machine's own (`ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`) and trust. Let's Renew only connects to a machine that presents that exact key, and never auto-accepts keys; if a key legitimately changes, forget the old one and trust the new one. Use a dedicated user that can write only to the certificate directory. The package is installed in the container when issuing or renewing, so it is available again after a container rebuild.

Plugin credentials and options are encrypted with Fernet before being written to PostgreSQL. Certificates, Certbot account state, dynamically installed DNS plugins and deployment data are persisted under `./data`, and the database in the `letsrenew-db` volume. DNS plugins are third-party code and run inside the container; only install packages you trust.

The initial version focuses on a single local administrator, DNS-01 issuance, monitoring, scheduled/manual renewal, and directory-based deployment. `make down` intentionally does not delete data; remove `./data` and `.env` yourself only when you want to permanently erase the instance and its keys.

## Development and automation

Every pull request and push to `main`/`master` runs the CI workflow: Ruff (lint and format), Pyright, Bandit, `pip-audit` and pytest with branch coverage (90% minimum) for the API; ESLint, Prettier, vue-tsc, Vitest with coverage (90% minimum), a production build and `npm audit` for the web app; Playwright browser specs; and a container job that lints the Dockerfile, scans the source and the built image with Trivy, and smoke tests the running container. A SonarQube Cloud job (project `brianbaggs35_letsrenew`, settings in `sonar-project.properties`) holds the code to its quality gate and fails the pull request, listing each issue, if any are open. CodeQL and a workflow security audit (zizmor) run as their own workflows, and Dependabot proposes dependency updates weekly. Publishing a GitHub Release automatically runs the release workflow, which builds, scans and smoke tests the image for amd64 and arm64, publishes one multi-platform image with versioned and `latest` tags to GHCR, and signs a build provenance and an SBOM attestation for it; check an image with `gh attestation verify oci://ghcr.io/brianbaggs35/letsrenew:<version> --repo brianbaggs35/letsrenew`. GitHub does not trigger workflows when a release is first saved as a draft; to publish its image while it remains a draft, run the **Release** workflow manually from the Actions tab and enter the release tag:

```sh
git tag v1.0.7
git push origin v1.0.7
gh release create v1.0.7 --generate-notes
```

Python dependencies are locked with hashes: edit `backend/requirements.in` (or `requirements-dev.in`) and regenerate with `uv pip compile requirements.in --python-version 3.14 --generate-hashes --only-binary :all: -o requirements.txt` (and the same for `requirements-dev.in`) from `backend/`. Install with `pip install --require-hashes --only-binary :all: -r requirements.txt`.

The container frontend build uses the public Chainguard Node latest-dev image (currently Node 26.14.0) with npm 12.2.3; CI uses Node 26.14.0. The rest of the frontend toolchain is Vue 3, Vite 8, Tailwind CSS 4, shadcn/vue and TypeScript 6.0.3 (see [docs/frontend.md](docs/frontend.md) for the components and where they live). The app/test image uses Python 3.14.10.
