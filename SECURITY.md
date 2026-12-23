# Security Policy

## Scope and Deployment Model

Building Brain is designed as a **single-organization, self-hosted workspace** deployed on a private network or behind a trusted HTTPS reverse proxy/VPN.

- Do **not** use the property selector to isolate separate commercial customers on one database; use `scripts/provision.py` or separate containers/volumes per organization.
- Always configure strong unique values for `ADMIN_PASSWORD` (>= 12 characters) and `SECRET_KEY` (>= 32 characters), and enroll `ADMIN_TOTP_SECRET` in an authenticator app.
- Keep `COOKIE_SECURE=true` and `APP_ENV=production` in production deployments.

## Supported Components

| Component | Entry Point | Status |
| --- | --- | --- |
| Canonical web/mobile API | `backend/main.py` & `backend/access.py` | Active (Docker & Compose target) |
| Web PWA & team console | `static/` | Active |
| Mobile preview client | `mobile/` | Active preview |
| Backup & recovery CLI | `snapshot.py` | Active |
| Legacy/FacilityGuard MVP | `app/main.py` & `app/facilityguard.py` | Hardened MVP module |

## Security Controls

- **Fail-closed configuration**: Startup aborts when `SECRET_KEY` or `ADMIN_PASSWORD` is missing or uses template placeholders; `APP_ENV=production` additionally rejects short or known weak credentials.
- **Authentication & session hardening**: Signed `HttpOnly`, `SameSite=Lax` cookies (`Secure` when `COOKIE_SECURE=true`), server-side hashed session tokens (`sessions` table), PBKDF2-HMAC-SHA256 (600,000 iterations) user passwords, and replay-protected TOTP MFA (`used_codes`).
- **Brute-force & CSRF protection**: Persistent SQLite-backed rate limiting on `/api/login` and `/api/enroll`, `Sec-Fetch-Site` cross-site request rejection, and `X-Workspace-Action: team` enforcement on `/api/team/*`.
- **Upload & archive safety**: Extension and size validation, sanitized filenames, resolved path containment checks (`is_relative_to`), symlink rejection, `Content-Security-Policy: sandbox` on document downloads, and Zip Slip / symlink / checksum verification in `snapshot.py`.
- **Security headers**: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: same-origin`, `Cross-Origin-Opener-Policy: same-origin`, `Permissions-Policy`, `Cache-Control: no-store` on `/api/*`, and `Strict-Transport-Security` when `COOKIE_SECURE=true`.

## Reporting a Vulnerability

Please do **not** report security vulnerabilities in public GitHub issues, pull requests, or discussions.

Report suspected vulnerabilities privately via GitHub private vulnerability reporting (Security Advisories on `cuzzaintit321/building-brain`) or through the contact channel at [jasonpauledwards.com](https://jasonpauledwards.com/). Include:

1. Affected component/endpoint and version or commit SHA.
2. Clear reproduction steps or proof-of-concept request/payload.
3. Expected vs. observed behavior and potential impact.
