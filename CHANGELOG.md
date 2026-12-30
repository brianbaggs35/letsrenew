# Changelog

## 1.1.8

- Update the application version to 1.1.8 (LR-91).
- Updated to Python 3.15, FastAPI 0.170.4, Psycopg 3.3.11, reka-ui 2.13.1 and newer versions of the development tools, workflow audit (zizmor 1.34.0) and container base images. TypeScript stays on 6.0.3. A DNS plugin installed under the previous Python is installed again automatically the first time a certificate needs it (LR-92).

## 1.1.7

- Update the application version to 1.1.7 (LR-87).
- The **Providers** menu entry is now **DNS Providers**, and each provider has its own page: choose its name to see the plugin it uses and whether that is installed, which credentials are saved (secret values stay hidden), its plugin options and the certificates verified with it, and to edit, disable or delete it. The delete confirmation now says that a provider a certificate is still renewed with can't be deleted, and long certificate names no longer widen a phone screen (LR-88).
- Certificates added from a remote machine no longer fill the log with "Could not read the certificate on its remote machine" after a passing network problem, such as a DNS server that is not answering yet after a restart. A name the DNS server can't answer for just now is looked up again, and the six-hourly check tries an unreachable machine again after 1, 5 and 15 minutes. Only if all of that fails is a warning logged: one for the machine, naming its certificates, and it says whether the name is unknown or the DNS server did not answer (LR-89).
- Issuing and renewing now show what is happening: a window with a progress bar, the step being worked on (preparing the DNS plugin, verifying the domains, copying the files, running the hooks), the latest lines Certbot printed and how long it has been. It can be hidden while the work carries on, and it says why if something fails. **Renew now** no longer sits doing nothing for up to eight minutes first (Certbot's random delay, meant for unattended renewals), and setting up a new automation is no longer cut off by the web server after 60 seconds while Certbot is still working. API: send `X-Progress-Id` (32 hexadecimal characters) with the request and read `GET /api/progress/{id}` (LR-85).
- Choosing an event on the **Logs** page, or in a certificate's recent activity, now opens that event on its own page instead of the certificate: its level, certificate and time, everything that was printed, and a **Copy** button. Certbot's output is now kept for successful runs too, not only failures, and up to 20,000 characters of it; the list shows just its end. API: `GET /api/logs/{id}` (LR-86).
- Updated the CodeQL workflow to `github/codeql-action` 4.39.7. Dependabot now updates all the CodeQL steps in one pull request, because updating them one at a time left mismatched versions that failed CI (LR-90).

## 1.1.6

- Update the application version to 1.1.6 (LR-83).
- Automatic renewal can be set up without issuing a new certificate. The last step of **Set up automatic renewal** now has two buttons: **Issue and set up renewal**, as before, and **Set up automatic renewal only**, which keeps the existing certificate in use. The first new certificate is issued and copied to the chosen destination when the existing one is inside the renewal window, or when you choose **Issue now** on its page. API: `POST /api/certificates/{id}/renewal-only` (LR-82).
- SSH connections to remote machines no longer stay open after you are done with them. Closing a browse or folder-scan window (or leaving or closing the page) closes the machine's connection, once any request still using it has finished; adding, inspecting, issuing, renewing, copying, running a hook and the six-hourly check close theirs when they end; and changing or deleting a connection, or forgetting its host key, closes it too. While a window is open, browsing still reuses one login. API: `DELETE /api/remote-connections/{id}/session` (LR-73).
- DNS providers have a page of their own: **Providers** in the menu (they were a tab under Settings; the old address still opens them). Each provider, and the form for a new one, shows whether its plugin is installed and has an **Install plugin** button, so a plugin can be downloaded before a certificate needs it. API: `GET/POST /api/providers/plugins`. Also fixes plugin installation in the container, which had lost the `pip` it needs (LR-74).
- Updated dependencies: FastAPI 0.168.4, webauthn 3.1.0, Starlette 1.11.2 and other locked Python packages, the web app's build and lint packages, and uv 0.14.0 and newer Chainguard base images (Node 26.15.1) in the image build. TypeScript stays at 6.0.3 (LR-84).

## 1.1.5

- Update the application version to 1.1.5 (LR-81).
- The container job of CI built its image from cached layers that never refreshed, because the workflows passed the refresh build argument under a name the Dockerfile no longer reads (`APT_REFRESH` instead of `APK_REFRESH`), so the image kept an old glibc (2.44-r31, CVE-2026-136270) and the image scan failed. Both workflows now pass the right argument, so every build upgrades the Wolfi packages. A job that fails before the container starts also no longer fails again in its cleanup steps for lack of the `.env` file (LR-80).

## 1.1.4

- Update the application version to 1.1.4 (LR-79).
- A remote machine that lets the app log in but refuses to write the certificate (or its links) is no longer reported as "SSH connection to ... failed: [Errno 13] Permission denied". The log now says that the login worked, names the user and the folder, and what to change: for example, on OPNsense the folders under `/var/etc/acme-client` belong to root, so an administrator who is not root cannot write there (LR-78).

## 1.1.3

- Update the application version to 1.1.3 (LR-76).
- Update the frontend and backend packages to their latest versions, except TypeScript, which stays on version 6: FastAPI 0.168.0, Ruff 0.17.7, filelock 4.5.3, idna 3.22 and the newer versions of the web app's own dependencies in the lockfile (LR-77).
- Adding an existing certificate now only adds it: it is watched with its private key file, and nothing is renewed or issued, even for a certificate that has months left. The **Set up automatic renewal** buttons are gone from the add form and the folder scan (the buttons are now **Add certificate** and **Add selected**), on this machine and on a remote one. To renew or re-issue it, open the certificate afterwards and choose **Set up automatic renewal**; that page now shows the certificate and private key files it was added with, and opens with the folder of the certificate as the destination (LR-75).

## 1.1.2

- Update the application version to 1.1.2 (LR-70).
- Every browse window now shows the common name (CN) the same way: also the folder pickers (the copy destination, the folder to scan for certificates and a hook's folder), on this machine and on a remote one. The CN of a folder is read from the certificate inside it, and nothing is written (LR-69).
- Set up automatic renewal keeps the folder of the certificate you chose: it is filled in as the destination of the new one (on a remote machine), so it need not be browsed for twice. A note says the new files replace the ones in that folder until another is chosen (LR-71).
- The private key browse window now works like the certificate one: it opens in the folder of the certificate that was chosen (or where the key field already points) instead of starting over, and lists the same files with the same CN. Any file or folder field opens in the folder it already holds, falling back to the usual place when that cannot be read (LR-72).

## 1.1.1

- Update the application version to 1.1.1 (LR-66).
- The browse window now shows the common name (CN) of every certificate it lists, and of every folder that holds one (read from its `fullchain.pem`, `cert.pem` or `certificate.pem`), with the other names it covers, who issued it and when it expires, so a certificate in a folder named with an id, such as OPNsense's `acme-client/certs/67b0e5556d0591.89396230`, can be told apart before it is added. Nothing is written: the files are only read (the first 100 kB of each, at most 40 per folder and 15 seconds), keys and other files get no details, and folders chosen as a copy destination are not described (LR-65).
- Hooks can be reused: a new **Hooks** page (menu link directly below Automations) lists every hook and has full create, change and delete, and a choice of which managed certificates use each hook, so one hook, such as a copy to a folder or an nginx reload, can serve several certificates. A certificate's **After renewal** section gains **Use a hook** to pick an existing one, shows when a hook is shared, and **Stop using** leaves the hook for the others. Changing a hook changes it for every certificate that uses it, and each certificate keeps its own record of how the hook last went. Existing hooks are migrated automatically and keep working for the certificate they belonged to. API: `GET/POST /api/hooks`, `PUT /api/hooks/{id}/certificates`, `PUT/DELETE /api/certificates/{id}/hooks/{hookId}`, and a hook is now run with `POST /api/certificates/{id}/hooks/{hookId}/run` (it was `/api/hooks/{id}/run`) (LR-67).

## 1.1.0

- Update the application version to 1.1.0 (LR-62).
- Browsing or testing a remote machine no longer ends in "SSH connection timed out" when its name has an address that goes nowhere. The login gave up on the first such address after the connect time-out and never tried the others (an IPv6 address, or one on another network), while the host key check, which tries them all, had succeeded;, so it worked only when the working address happened to come first. Every address is now tried in turn, so one dead address costs 8 seconds instead of the whole login (LR-60).
- Every SSH failure now names the step that failed, instead of blaming a slow login: the name could not be found, which addresses were tried and how each failed, no SSH greeting, a key exchange that stalled or was cut off, a host key that changed (with what to do), or a refused login. The slow-login hint about `UseDNS` is kept only for a login that really timed out (LR-60).
- Add a Playwright spec that adds a mock remote machine (a real SSH and SFTP server started by the test run), trusts its host key and browses its certificate folders in the UI, and one that checks the message for a machine nothing answers on (LR-60).
- A remote connection can use a key file from your `~/.ssh`: `make up` now offers that folder (read-only) when it makes `.env`, or adds it to one that has no `SSH_KEYS_HOST_PATH` and no keys in `./data/ssh-keys`, so **Key file** lists the keys you already have instead of an empty folder. The form says whether the chosen key is protected by a passphrase, `GET /api/ssh-keys` now also lists the protected ones (`encrypted`), and pasting a key still works (LR-61).
- The ESLint configuration is now TypeScript (`eslint.config.ts`, loaded with `jiti` and type-checked with the rest of the web app) instead of JavaScript (LR-26).
- Pull requests into `master` no longer have to end in the neutral CodeQL and Trivy checks saying "1 configuration not found": `.github/scripts/delete-stale-code-scanning.sh` lists the code scanning configurations on `master` and, when asked with `--delete`, removes the ones that no workflow uploads any more (the old CodeQL `/language:python-javascript-typescript` and Trivy `.github/workflows/ci.yml:trivy`). It deletes nothing without `--delete`, and the README explains why the warning appears (LR-28).
- Update every dependency that had a newer version, except TypeScript, which stays on 6 until 7 can be adopted (LR-63):
  - Backend: certbot and acme 5.11.0, FastAPI 0.166.0, uvicorn 0.56.0 with uvloop 0.24.0, pip 26.3.1, psycopg 3.3.10, httpx2 and httpcore2 2.18.1 (development), and the locked filelock 4.4.2 and platformdirs 4.14.10.
  - Web app: `@lucide/vue` 1.89.0, `eslint-config-prettier` 10.2.0, `typescript-eslint` 8.75.0, Vite 8.4.2 with Rolldown 1.4.0, and the locked `@babel/*` 7.29.18 and 8.1.6, `@tanstack/vue-virtual` 3.13.59, `ws` 8.23.2, `glob`, `lru-cache`, `minimatch`, `caniuse-lite` and `electron-to-chromium`.
  - Dockerfile: the uv helper is already the latest (0.13.13); the Chainguard base image digests could not be checked from the build machine and are left to Dependabot.

## 1.0.9

- Update the application version to 1.0.9 (LR-57).
- Browsing and scanning a remote machine, such as OPNsense, no longer ends in "SSH connection timed out" when the machine is just slow to log in to or has no working SFTP. Logging in is given up to a minute (it was 15 seconds) and these requests now wait up to four minutes through nginx. A machine whose SFTP does not start, such as one whose login shell is a menu, is browsed, read and written with ordinary commands instead, so tracking its certificates and copying renewed ones to it still work. **Test connection** says whether SFTP or commands are used and how long the login took, a failed folder listing stays on screen with a **Try again** button, and each kind of failure (slow, refused, wrong login, name not found) says what to check (LR-58).
- Toast notifications follow the light and dark theme: in the dark theme they were drawn with a light background, because the toaster was never told the theme. It now follows the theme switch and the system preference (LR-56).
- Update dependencies, except TypeScript, which stays on version 6: `@lucide/vue` 1.88, Prettier 3.10.2 and vue-tsc 3.4 with the other frontend packages that had patch releases, cryptography 51.0.1, FastAPI 0.165.2, httpx2 2.18 and the rest of the locked Python packages (idna, filelock, opentelemetry-api), and uv 0.13.13 in the Dockerfile (LR-59).

## 1.0.8

- Update the application version to 1.0.8 (LR-54).
- Browsing, scanning and tracking certificates on a remote machine no longer time out for no reason: one SSH connection to each machine is kept open for a short while and shared, instead of logging in again for every click, with keep-alive messages, a limit on how long any request may wait, and a connection that has failed or gone quiet is closed and replaced. A time-out now says so, with the connection's name (LR-52).
- Scanning a folder looks through the folders below it (up to three levels) several at a time, finishes within about 40 seconds with what it found, and says how many folders it did not get to. The list shows Let's Encrypt certificates and offers to show certificates from other authorities too (LR-52).
- Finding certificates on a remote machine now finds the private key when it is kept apart from the certificate, as OPNsense's ACME client does (`certs/<id>/` and `keys/<id>/`), shows a certificate by its first domain when its folder is only an id, and remembers the key when remote certificates are tracked, instead of showing "No key" (LR-53).
- Tracking many certificates at once no longer fails with a 504 gateway time-out or stops partway: the machine is logged in to once, a machine that can't be reached is tried once, and anything left when time runs out is reported so it can be tracked again (LR-53).
- A certificate that is only being watched has a **Set up automatic renewal** button on its page. It reads the certificate for its domains and opens the renewal wizard, and issuing the new certificate turns the watched entry into one that Let's Renew renews and copies to the destination you choose (LR-53).
- A new install starts with a setup wizard instead of a generated password. `make up` no longer needs `APP_PASSWORD`: the container prints a one-time setup code in its log (and `make setup-code` shows it), the wizard checks it, creates the admin account with a username and password, tests and saves the Let's Encrypt email, and offers the remote machines step. Sign-in now asks for the username as well as the password, the username can be changed under Settings → Profile, and setting `APP_PASSWORD` still creates an account named `admin` without the wizard (LR-24).
- Renewing a certificate, or several at once, from the web page no longer fails with a gateway time-out after a minute: nginx now gives renewing by a certificate's UUID address, and renewing many, the same long wait as issuing (LR-55).

## 1.0.7

- Browse existing local or remote certificates, prefill their domains, and set up LetsRenew-managed renewal with automatic deployment (LR-44).
- Scan a folder, such as Certbot's `/etc/letsencrypt/live`, on this machine or over SSH to find every existing certificate and track them all at once. Browsing a remote machine starts in a configurable certificate directory (LR-44).
- Hooks after a renewal: copy the files to another directory, create symlinks to them, or run a command over SSH, such as reloading nginx. Hooks run in order after every issue and renewal, show how they last went and can be run on demand (LR-44).
- A Deployment tab in Settings for the remote certificate directory, switching on remote commands and their time limit; the README explains getting renewed certificates from the container to the host (LR-44).
- Long unbroken text, such as a pasted private key, no longer stretches forms and buttons past their cards: text areas wrap and cap their height, and field hints and messages break long words (LR-48).
- Managed certificates now renew when 14 days or fewer remain, instead of 30, unless you have saved another value under Settings (LR-51).
- Add a Logs page with a menu link that shows what happened to each certificate (issues, renewals, copies, hooks, automatic renewals, imports and failures), with filters by certificate and level, older events on request, and a View logs link on each certificate (LR-49).
- Remote connections can use key files: a read-only `/ssh-keys` mount (`SSH_KEYS_HOST_PATH`, `./data/ssh-keys` by default) holds the keys, the connection form lists them, and a key file is checked, passphrase included, when it is saved. A path outside the folder is refused. A passphrase on a key file now works, which it didn't before (LR-47).
- Certificates and renewal automations are addressed by a random UUID instead of a counting number, in the web addresses and the API, so one can't be guessed from another. Existing ones are renumbered once on the first start and keep their automations, hooks and logs. An old numeric bookmark opens the certificates list (LR-46).
- Manage automation opens the automation's own page instead of the list: its schedule, copy destination (which can be changed there), hooks and latest events, with Renew now, Pause or Resume, and Remove. The Automations list has a Manage link on each row, and changing a copy destination can be cancelled (LR-41).
- The Status page puts a space after "Version:", and each component has a Details page with what it does and more information: how long the application has been running and what it tracks, the API's package versions, the database's size and contents, the HTTPS certificate nginx serves, the Python runtime and the Certbot DNS plugins. The new `GET /api/status/{component}` serves it (LR-40).
- A DNS provider can be edited after it is saved, for example when a key expires: change its name, replace credentials and change its options with **Edit**. Saved keys are never shown, so anything left empty keeps its saved value. Every key, token and secret is now hidden as you type it, including the IONOS API key prefix and the same kind of field for the other providers, and credentials are kept away from password managers (LR-38).
- Update the application version to 1.0.7 (LR-45).
- Add a Profile page for changing the admin password and managing passkeys (LR-42).

## 1.0.6

- Add a Status page with live service health and application, PostgreSQL, nginx, Python and Certbot versions (LR-37).

- Added an original LetsRenew logo and favicon, shown in the navigation (LR-36).

- Create, pause, resume and remove renewal automations, with optional post-renew copy workflows, from the Automations page or certificate details (LR-34).

## 1.0.5

- Use the public Chainguard Node image for frontend builds so local container builds no longer require access to the private image registry (LR-29).
- Use the default IONOS DNS API endpoint when the optional endpoint is omitted, so the Certbot plugin can read the credentials file (LR-30).

## 1.0.4

- `make up` prints the address with the HTTPS port and server name from `.env`, so a custom port such as `4433` is shown correctly. The README explains how to set one (LR-21).
- Renew several managed certificates at once from a page on the certificates list: pick the certificates and an enabled DNS provider, then see each one's outcome. One failure does not stop the others (LR-18).
- Change where a managed certificate is copied from its page: a wizard saves the new local or remote directory and copies the current files there at once; later renewals copy there (LR-2).
- A certificate wizard for issuing a certificate, in four steps: where it goes (local or remote), its name and domains, the DNS provider that verifies it, and a review before it is issued (LR-8).
- DNS providers can be switched on or off. Only enabled providers are offered to verify new certificates, and the API refuses to issue with a disabled one (LR-10).
- Updated multiple frontend and backend dependencies.

## 1.0.3

- The web app is rebuilt with shadcn/vue, Tailwind CSS and Vite: a responsive layout, a light and dark theme, toasts for results, and a summary of expiring certificates (LR-9). The components are documented in docs/frontend.md.
- Shared components (page header, section card, stat card, empty state, item row, status badge, form field, confirm dialog); removing a certificate or DNS provider now asks for confirmation (LR-7).
- A collapsible side menu and a Settings page: the Let's Encrypt account email, staging environment and renewal threshold, DNS providers set up with each provider's own fields (Amazon Route 53 and Google Cloud DNS now get their credentials the way their Certbot plugins expect), and saved remote SSH connections with encrypted secrets (LR-5).
- A dashboard: certificates that expire soonest, a health breakdown, a warning when certificates need attention, and first-run steps (LR-4).
- Local and remote certificates: a remote certificate is copied to another machine over SFTP (SSH) whenever it is issued or renewed, or read from there to watch its expiry; copying a local certificate to a directory is optional. SSH logins use a password, a pasted key or a key file, the port can be changed, and each machine's host key is confirmed once and then pinned (LR-1).
- A certificate index with search, type (local or remote), status and renewal filters and sorting, showing when each certificate was issued and when it expires; a page to add certificates; and a page for each certificate with its validity, files, renewal and domains (LR-3).

## 1.0.2

- The API reports its version in the OpenAPI document and the health check.
- CI, SonarQube, CodeQL and an attested multi-architecture release workflow (LR-12).
- Existing SonarQube issues fixed; Python dependencies are locked with hashes (LR-13).
- PostgreSQL 18 (UNIX socket) replaces SQLite, nginx serves HTTPS, and everything ships in one image; Let's Renew can issue and renew the certificate it serves itself (LR-11). Existing SQLite data is imported on first start.

## 1.0.0

- First release: import and monitor certificates, issue Let's Encrypt certificates with DNS-01 plugins, renew them automatically and deploy the files.
