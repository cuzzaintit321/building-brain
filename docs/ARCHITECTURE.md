# Architecture Overview

Building Brain is a self-hosted facility maintenance and property intelligence platform backed by FastAPI and SQLite.

## System Topology

```mermaid
flowchart LR
    Web["Web PWA (static/)"] --> API["FastAPI App (backend/main.py)"]
    Mobile["Mobile App (mobile/App.tsx)"] --> API
    API --> Access["Auth & MFA (backend/access.py)"]
    API --> DB["SQLite WAL DB (data/buildingbrain.db)"]
    API --> Uploads["Uploaded Files (data/uploads/)"]
    API -. "Optional OPENAI_API_KEY" .-> OpenAI["OpenAI Responses API"]
    Backup["Backup CLI (snapshot.py)"] --> DB
    Backup --> Uploads
```

## Components

| Path | Role |
| --- | --- |
| `backend/main.py` | Canonical Building Brain 2.0 API server (`Dockerfile` / `compose.yaml` entrypoint) |
| `backend/access.py` | Role-based team invitations, TOTP MFA enrollment, PBKDF2-SHA256 verification, and session digests |
| `static/` | Responsive web workspace & PWA (`index.html`, `app.js`, `team.html`, `team.js`, `geolocation.js`, `sw.js`) |
| `mobile/` | React Native / Expo online field client (`App.tsx`) |
| `snapshot.py` | Online SQLite + attachment ZIP backup and integrity-checked restore tool |
| `scripts/setup.sh` | Generates private `.env` credentials from `.env.example` |
| `scripts/provision.py` | Clones standalone loopback-bound Compose customer installations |
| `app/` | Original Building Brain MVP (`app/main.py`) and FacilityGuard CMMS module (`app/facilityguard.py`) |

## Data & Synchronization Model

- **SQLite WAL & Foreign Keys**: `backend/main.py` opens SQLite connections with `PRAGMA foreign_keys=ON`, `PRAGMA busy_timeout=10000`, `PRAGMA synchronous=NORMAL`, and `PRAGMA journal_mode=WAL`, executing an explicit rollback on uncaught context exceptions and a `wal_checkpoint(TRUNCATE)` on graceful shutdown.
- **Transactional Sync Revision**: Database triggers (`sync_*`) increment `workspace_sync.revision` inside the same write transaction across `properties`, `assets`, `orders`, `pm`, `notes`, `documents`, and `knowledge`. Web and mobile clients poll `/api/sync` every 5 seconds to reload only when changes occur.
- **Optimistic Concurrency**: `PUT /api/orders/{oid}` and `PATCH /api/orders/{oid}/status` verify `previous_status` / `previous` before updating, returning `409 Conflict` if another client changed the record.

## Security & Trust Boundaries

1. **Single-Organization Boundary**: A single deployment serves one organization (`admin`, `technician`, and `viewer` roles). Separate customers must run separate instances (see `RELEASE.md` and `scripts/provision.py`).
2. **Authentication & Sessions**: Sessions use Starlette signed cookies (`HttpOnly`, `SameSite=Lax`, configurable `Secure`) paired with SHA-256 session token digests and credential-bound HMAC tags (`tag`) in SQLite `sessions`. Rotating credentials or `SECRET_KEY` immediately invalidates active sessions.
3. **CSRF & Origin Defense**: Mutating requests reject `Sec-Fetch-Site: cross-site` or `same-site` headers; `/api/team/*` mutations additionally require `X-Workspace-Action: team`.
4. **File & Backup Confinement**: Document and photo downloads validate normalized filenames and enforce `resolve().is_relative_to(...)` inside `data/uploads/`, serving documents with `Content-Security-Policy: sandbox`. Backup restoration in `snapshot.py` rejects path traversal, symlinks, and SHA-256 manifest mismatches, and strips `sessions` and pending `members` invitations during restore.
5. **AI Grounding**: Without `OPENAI_API_KEY` (or with `AI_PROVIDER=none`), Building Brain performs deterministic local retrieval and never transmits property data externally.
