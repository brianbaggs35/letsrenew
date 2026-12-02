# Changelog

## 1.0.2

- The API reports its version in the OpenAPI document and the health check.
- CI, SonarQube, CodeQL and an attested multi-architecture release workflow (LR-12).
- Existing SonarQube issues fixed; Python dependencies are locked with hashes (LR-13).
- PostgreSQL 18 (UNIX socket) replaces SQLite, nginx serves HTTPS, and everything ships in one image; Let's Renew can issue and renew the certificate it serves itself (LR-11). Existing SQLite data is imported on first start.

## 1.0.0

- First release: import and monitor certificates, issue Let's Encrypt certificates with DNS-01 plugins, renew them automatically and deploy the files.
