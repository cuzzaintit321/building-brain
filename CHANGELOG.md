# Changelog

All notable changes to Building Brain are documented in this file.

## [Unreleased]

### Security & Reliability Hardening
- Updated pinned Python dependencies in `requirements.txt` (`fastapi`, `uvicorn`, `python-multipart`, `python-docx`, `pypdf`, `httpx`, `pyotp`) to address published CVEs reported by `pip-audit`.
- Enforced production secret length/placeholder validation (`APP_ENV=production`), disabled public `/openapi.json` schema exposure in `backend/main.py`, and added `/health` readiness alias alongside `/health/ready`.
- Added persistent rate limiting on `/api/enroll`, stale TOTP step cleanup, SQLite transaction rollback on exceptions, `PRAGMA synchronous=NORMAL`, and clean WAL checkpointing on shutdown.
- Hardened file upload/download/photo endpoints in `backend/main.py` and `app/main.py` with filename sanitization, resolved path containment checks, symlink rejection, and sandbox CSP headers on downloads.
- Fixed missing `BasicAuthMiddleware` registration in `app/main.py`, added security headers and `/health/ready` in `app/main.py`, neutralized CSV formula injection in `app/facilityguard.py`, and replaced `urllib.request.urlopen` with scheme-validated `httpx.Client` in `app/ai.py`.
- Eliminated dynamic SQL f-strings across `app/db.py`, `app/main.py`, `app/facilityguard.py`, `app/search.py`, and `backend/main.py`.
- Added Zip Slip, symlink, and manifest validation checks in `snapshot.py`, and replaced `innerHTML` message/selector rendering in `static/app.js` and `app/static/facilityguard.html` with DOM APIs.
- Added `.dockerignore`, hardened `Dockerfile` (`HEALTHCHECK`, `APP_ENV=production`, bounded graceful shutdown), updated `compose.yaml` (`env_file` `required: false` for clean `docker compose config`), expanded CI checks in `.github/workflows/web-mobile.yml` with `pull_request` trigger, and added regression tests in `tests/test_security_hardening.py`.
- Added `SECURITY.md`, `CONTRIBUTING.md`, `CHANGELOG.md`, and `docs/ARCHITECTURE.md`.

## [0.2.0] — Web & Mobile Workspace
- Added shared FastAPI + SQLite (`backend/main.py`) workspace with transactional `workspace_sync` revision tracking, responsive PWA (`static/`), and React Native / Expo mobile preview (`mobile/`).
- Added role-based workspace accounts (`admin`, `technician`, `viewer`), invitations with TOTP MFA and session revocation (`backend/access.py`), persistent login rate limiting, security headers, and `/health/ready`.
- Added property knowledge management (`knowledge` table), browser geolocation matching (`static/geolocation.js`), online SQLite backup/restore (`snapshot.py`), and isolated instance provisioning (`scripts/provision.py`).

## [0.1.0] — Initial MVP & FacilityGuard
- Initial Building Brain property-scoped RAG/document search (`app/main.py`, `app/db.py`, `app/ingest.py`, `app/search.py`, `app/ai.py`).
- Added FacilityGuard operations module (`app/facilityguard.py`) for work orders, preventive maintenance plans, inspections, and CSV export.
