# LetsRenew

LetsRenew is a single-container certificate manager with a Vue/TypeScript web UI and a Python API. It monitors imported PEM certificates, issues Let's Encrypt certificates using DNS-01 plugins, renews managed certificates when they are within 14 days of expiration, and deploys the renewed `fullchain.pem` and `privkey.pem`.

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
| `SSH_KEYS_HOST_PATH` | `./data/ssh-keys` | The host folder with the SSH private keys that remote connections can use, mounted read-only at `/ssh-keys`. |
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
* **Find existing certificates:** on **New certificate**, **Scan a folder for certificates** lists every certificate in a folder, on this machine (the folder mounted at `/certificates`, opening at its `live` directory) or on a remote machine over SFTP (opening at the *certificate directory on remote machines* setting, `/etc/letsencrypt/live` by default). Pointing at a Certbot folder (one that has a `live` directory) scans `live`. Tick the ones to track and choose **Track selected**, or choose **Set up renewal** on one to adopt it. A certificate can live in any folder: use **Browse**, or type the path.
* **Add an existing certificate:** choose **Track only** to monitor a certificate without changing how it renews, or choose **Set up automatic renewal** to have LetsRenew inspect its DNS names, issue a replacement through the configured DNS provider, and create its renewal automation. The original files and renewal setup are left untouched. For an existing host Certbot tree, set `CERTIFICATES_HOST_PATH=/etc/letsencrypt`; it is mounted at `/certificates`. Browse to paths such as `/certificates/live/example.com/fullchain.pem`. The full tree must be mounted because Certbot's `live/` files link into `archive/`. Use the separate `/deploy` mount as the renewal destination rather than deploying into the original Certbot tree.
* **Deploy and auto-renew:** LetsRenew keeps its own Certbot state under `./data/letsencrypt`. During adoption, choose where the replacement goes. The default local deployment mount is `/deploy` (host directory `./data/deploy`); set `DEPLOY_HOST_PATH` in `.env` to a host directory that the app can write to, for example `/etc/ssl/letsrenew`. Select a subdirectory such as `/deploy/example.com`. LetsRenew writes `fullchain.pem` and `privkey.pem` there after issuance and each successful renewal. Configure your web server to use these files before retiring the old Certbot renewal. Do not deploy over another Certbot's `live/` lineage: its files and renewal configuration belong to that Certbot.
* **Remote certificates:** add and trust an SSH connection under Settings. Choose a certificate on that machine and select **Set up automatic renewal** to issue a replacement and copy it over SFTP to a dedicated directory on the same machine after issuance and every renewal. A remote source and destination can use the same connection; no shell access is used. Use a dedicated SSH account with read access to the source certificate and write access only to the deployment directory.
* **Hooks after a renewal:** open a managed certificate and add steps under **After renewal**. They run in order after every issue and renewal, once the certificate has reached its copy destination, and a failing hook does not stop the others. Each shows how it last went and can be run on demand. There are three kinds:
  * **Copy the files** to another directory (`fullchain.pem` and `privkey.pem`, or all four Certbot files with `cert.pem` and `chain.pem`), in the mounted `/deploy` folder or on a remote machine over SFTP. Files are written under a temporary name and renamed into place, with `0600` on the key.
  * **Link to the files** creates symlinks in a directory that point at the same-named files in another directory, replacing what is there atomically. On a remote machine the target files must already exist (copy them first); in the mounted folder the target is a path as the host sees it.
  * **Run a command over SSH**, such as `sudo systemctl reload nginx`, on a remote machine after the files are in place. It is off until you switch on *Allow hooks to run commands on remote machines* under Settings → Deployment, runs as the connection's user and is stopped after the configured number of seconds. A non-zero exit status marks the hook as failed.
* **Renewal automations:** adopted and newly issued managed certificates renew automatically when they reach the configured renewal window; checks run every six hours. Pause/resume or remove an automation on the Automations page. Removing one stops scheduled renewal but leaves its certificate and deployed files tracked, and manual renewal remains available. LetsRenew copies the files but does not reload an unrelated web server; configure its service to reload when appropriate, or reload it once when switching to the new path.
* **Logs:** the **Logs** page lists what happened to each certificate, newest first: issuing and renewing (with what Certbot said when it fails), copies to a destination, each hook's outcome, automatic renewal starts, imports, and remote certificates that could not be read. Filter by certificate or level (info, warning, error), load older events in pages, or open a certificate's own logs from its page with **View logs**. A log is kept for 90 days, and it stays after the certificate stops being tracked. Command output is cut to 3,000 characters; unexpected errors are shown as "See the server log" and are written in full only to the server log. The API is `GET /api/logs` (`certificate`, `level`, `limit` up to 500 and `before`, the id of the last event already read).
* **Deployment settings:** under Settings → Deployment, set the certificate directory on remote machines (where browsing and scanning start), whether hooks may run commands on remote machines, and how many seconds a command may take.
* **Settings:** under Settings, save the Let's Encrypt account email (used when issuing), choose how many days before expiry managed certificates renew (14 by default; the `RENEW_BEFORE_DAYS` variable is the starting value, and a value you save here takes over), and switch on Let's Encrypt's staging environment to try things with untrusted test certificates.
* **Profile:** change the admin password and register or remove passkeys for passwordless sign-in. Password changes revoke other active sessions. Passkeys use the browser's built-in WebAuthn support and require HTTPS.
* **DNS plugins:** IONOS, Amazon Route 53, Cloudflare and other common Certbot DNS plugins are set up with a form that asks for that provider's own keys; Route 53 uses the standard AWS access key variables and Google Cloud DNS a service account JSON. For other Certbot DNS plugins, choose "Another Certbot DNS plugin" and give its PyPI package name and Certbot plugin identifier.
* **Local and remote certificates:** a *local* certificate is a file in the host directory mounted at `/certificates`; local deployment writes to the host directory mounted at `/deploy`. A *remote* certificate is read over SFTP, and managed renewals are copied to the selected remote directory after issuance and every successful renewal.
* **Remote connections:** under Settings, save the SSH details (host, port, user, and a pasted private key, a key file from the key folder, or a password) of the machines that certificates live on or are copied to. Their secrets are encrypted like DNS credentials and are never shown again. Files travel over SFTP, which uses the same encrypted SSH connection as a login (the successor to `scp`, with no shell involved), through [Paramiko](https://www.paramiko.org). Each file is written under a temporary name with its final permissions (`0600` for the private key) and then renamed into place. **Key files:** the container can't see your home folder, so a key file is read from one folder that is mounted read-only at `/ssh-keys`: `./data/ssh-keys` by default, or the host folder in `SSH_KEYS_HOST_PATH`. Use a folder that holds only the keys LetsRenew needs, ideally keys made just for it (`ssh-keygen -t ed25519 -f ./data/ssh-keys/letsrenew`, then add the `.pub` file to the remote user's `authorized_keys`), rather than your whole `~/.ssh`: everything in the folder is readable by the container, though the app only ever reads the key file you choose. Put the key there, make it readable by the user that runs `make up` (the container's API runs as that user), then run `make up` once to mount it. On the connection form, choose the file from the list under **Key file**; only private keys in that folder are listed, a path anywhere else is refused (links that lead outside the folder too), and the file is checked when you save, including its passphrase. Pasting the key still works if you'd rather not mount anything. Use "Test connection" first: the first time, it shows the machine's host key fingerprint, which you compare with the machine's own (`ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`) and trust. Let's Renew only connects to a machine that presents that exact key, and never auto-accepts keys; if a key legitimately changes, forget the old one and trust the new one. Use a dedicated user that can write only to the certificate directory. The package is installed in the container when issuing or renewing, so it is available again after a container rebuild.

### Getting certificates onto the host

The app runs in a container, so it only sees the folders you mount into it: `CERTIFICATES_HOST_PATH` at `/certificates` and `DEPLOY_HOST_PATH` at `/deploy`. Anywhere else on the host, such as `/etc/letsencrypt/live`, is reached over SSH instead, with the same connection the app uses for remote machines. Two ways to place a renewed certificate where a service reads it:

1. **Copy straight to the final place.** Add a remote connection for the host (see below), then add a **Copy the files** hook on the certificate with that connection and the directory the service reads, for example `/etc/letsencrypt/live/example.com`. Add a **Run a command over SSH** hook to reload the service.
2. **Stage in the mounted folder, then link.** Deliver the certificate to `/deploy/example.com` (host path `$DEPLOY_HOST_PATH/example.com`), then add a **Link to the files** hook on the host connection: the directory is where the service looks, such as `/etc/letsencrypt/live/example.com`, and the directory the links point to is the host path of the staged files, such as `/srv/letsrenew/example.com`. The links keep working after every renewal because only the staged files change.

To reach the host's own SSH server from the container, use an address the container can route to. On Linux, add `extra_hosts: ["host.docker.internal:host-gateway"]` to the service in `compose.yaml` (or use the bridge gateway, usually `172.17.0.1`) and save a connection to that name. Give the connection a dedicated account that can write only where the hooks need to (and, for reload commands, may run only the reload through `sudo`). The host key is confirmed once and pinned, as for any remote connection. Hooks only change files and links they were told about; they never touch another Certbot's `archive/` or its renewal configuration.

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
