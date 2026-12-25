# Building Brain

[![Web and mobile CI](https://github.com/cuzzaintit321/building-brain/actions/workflows/web-mobile.yml/badge.svg)](https://github.com/cuzzaintit321/building-brain/actions/workflows/web-mobile.yml)

![Building Brain cover](assets/building-brain-cover.png)

Building Brain is a self-hosted maintenance workspace for the web, Android, and iOS. Create a work order in your browser, open it on your phone at the equipment, and mark it complete. The browser picks up the change automatically.

[Set up the server](#deploy-the-web-workspace) · [Environment variables](#environment-variables) · [API endpoints](#api-endpoint-summary) · [Connect a phone](#connect-a-phone) · [Architecture](docs/ARCHITECTURE.md) · [Security](SECURITY.md) · [Mobile development](mobile/README.md)

**Current release** — Web and mobile support one workspace with an administrator and optional named viewers, technicians and supervisors. Both clients require a network connection. Existing sessions require a fresh login after this upgrade.

### Named workspace access

Leave the username blank for the administrator. Viewers can read **all** workspace records and downloads. Technicians can also change work order status, complete preventive maintenance and add notes. Supervisors have read-only access to ordinary workspace records plus location access for explicitly assigned technicians. The API rejects other writes even when a control is visible. Use separate installations for different customers.

For a new installation, use **Team access** in the web sidebar. [Read the rollout and recovery instructions](RELEASE.md) before upgrading. A new invitation requires a password and an authenticator. Team access only manages accounts created through that page.

For legacy accounts managed through WORKSPACE_USERS, generate a password hash locally with Python 3. Use a unique strong password for each person.

```sh
python3 -c 'import getpass,hashlib,secrets; s=secrets.token_bytes(16); print(s.hex()+":"+hashlib.pbkdf2_hmac("sha256",getpass.getpass().encode(),s,600000).hex())'
```

Add the following to the private .env file, replacing HASH with the full output. Use role viewer for read-only access. Recreate the container after changes. Removing a user or changing their hash invalidates their access.

```dotenv
WORKSPACE_USERS='{"sam":{"role":"technician","hash":"HASH"}}'
```

## What you can do

| Task | Web workspace | Native mobile preview |
| --- | --- | --- |
| Properties | Create properties, set locations, and detect a nearby property | Choose a property and switch sites |
| Work orders | Assign work, set priority and due dates, and record resolutions | Create, search, start, and complete orders |
| Equipment | Register assets, models, serial numbers, and warranty dates | Search for equipment and check its location and model |
| Preventive maintenance | Schedule recurring tasks and write checklists | Read checklists and mark tasks complete to advance the due date |
| Field notes | Review notes and attach photos | Add and search text notes |
| Workforce | Supervisor map, geofences, assignments, optional limited history | Explicit on-duty location sharing in the foreground |
| Building knowledge | Index manuals, approve lessons, and ask questions with source references | Look up equipment and notes in the field |

## How the two apps stay connected

The browser and phone sign in to the same HTTPS server. Each has its own session. FastAPI reads and writes one SQLite database, so there is no separate phone database to merge.

While active, both apps check the server for changes every **five seconds**. When a record changes, the server updates a revision number in the same database transaction. The clients use that number to decide when to reload records. To refresh immediately, click **Refresh** on the web or pull down on the phone.

The browser defers automatic updates while an edit dialog or AI conversation is open. A phone status update preserves the assignee and other details entered on the web. If the status has already changed, refresh and review the latest order before trying again.

## Deploy the web workspace

Use a Linux host with Git, Python 3, Docker, and the Docker Compose plugin. Set up an HTTPS reverse proxy with a certificate trusted by both devices. Keep the service on a private network or VPN. New installations use administrator MFA. Login attempts are limited across the installation. Keep separate companies on separate installations.

For a fresh installation, run these commands on the server.

```bash
git clone https://github.com/cuzzaintit321/building-brain.git
cd building-brain
sh scripts/setup.sh
sudo install -d -m 750 -o 10001 -g 10001 data
docker compose up -d --build
docker compose ps
```

The setup script generates a private `.env` file and leaves an existing one intact. Enroll `ADMIN_TOTP_SECRET` as a time-based authenticator key. Sign in with `ADMIN_PASSWORD` and a fresh six-digit code. Keep `SECRET_KEY` on the server and leave `COOKIE_SECURE=true` for HTTPS.

Compose binds host port **8124** to **127.0.0.1 only**, keeping the administrative workspace off public interfaces by default. Use a same-host HTTPS reverse proxy or a secure VPN/tunnel for remote access; do not publish the port publicly without an access policy. If Caddy runs on the same host, a minimal example for a hostname you control is

```caddyfile
brain.example.com {
    reverse_proxy 127.0.0.1:8124
}
```

Replace the example hostname and configure DNS for your network. If your proxy runs inside a container, use an upstream it can reach. Open the HTTPS address in a browser and sign in. The first launch includes a sample property you can use for testing.

## Connect a phone

1. In the web workspace, choose **Connect phone**. In a mobile browser, look under **More**.
2. Open the displayed HTTPS address in the phone's browser. Confirm that it reaches your workspace without a certificate warning. A phone's `localhost` points to the phone itself.
3. Install the native preview using the platform instructions below.
4. Enter the same HTTPS address, username, password and fresh authenticator code in the updated app. Include a nonstandard port if needed. Leave off paths such as `/api`.
5. Select the same property on both devices and look for **Connected**.

| Platform | How to get the app |
| --- | --- |
| Android | Sign in to GitHub, open [Web and mobile builds](https://github.com/cuzzaintit321/building-brain/actions/workflows/web-mobile.yml), and choose a run with a successful **mobile** job. Download **Building-Brain-Android-preview** under Artifacts, extract the ZIP, and install the ARM64 APK. Artifacts expire after 14 days. |
| iOS | Follow the [React Native and Expo instructions](mobile/README.md#build-from-source) on macOS with Xcode. The automated build exports an iOS JavaScript bundle. A signed iPhone app requires a separate build. |

Neither preview is listed in an app store. You can also use the responsive web workspace directly in a phone browser.

### Check both directions

1. **Phone to web** — In **Work orders**, create an order called *Inspect rooftop unit*. Watch for it in the browser without reloading the page.
2. **Web to phone** — Edit the order in the browser, enter an assignee, and save. Check that the name appears on the phone.
3. **Complete the loop** — Tap **Start order**, then **Complete order**. Confirm the browser shows **Completed** and still displays the assignee.

If the devices disagree, first compare the server address and selected property. Keep both clients in the foreground, close any open web editor, and refresh. If the phone says **Reconnecting…**, check network access and the HTTPS certificate. If sign-in succeeds but updates fail, make sure the server is running the current backend.

## Property knowledge and location

**Ask Brain** searches the selected property's documents, equipment, notes, completed repairs, and approved lessons. Upload PDF, DOCX, TXT, or Markdown files through the web app. Use **Property Knowledge → Teach Brain** to record a lesson with a brand, model, and source. Choose the matching asset when asking a model-specific question.

Without an API key, the app returns relevant excerpts locally. Setting `OPENAI_API_KEY` in `.env` enables optional AI answers. The server sends the question, selected equipment details, and matching excerpts to OpenAI. Only use records you are authorized to share. Verify instructions against the correct manual and site procedures before acting.

**Detect property** uses browser location permission and saved property centers. Under **Property GPS settings**, enter coordinates and a radius from 25 to 2,000 meters. Confirm the site manually when boundaries overlap or indoor accuracy is poor. The browser performs property detection locally, independently of opt-in workforce sharing.

## Workforce tracking

Workforce tracking is **off by default**. It is separate from nearby-property detection and does not track users merely because they sign in.

1. Use **Team access** to create individual technician and supervisor accounts. Administrators can manage tracking for the whole private installation; supervisors can see only their assigned technicians' shared locations. Viewers and other technicians cannot see workforce locations.
2. Open **Workforce tracking** in the sidebar (or mobile More menu). Set the policy to enabled and select history retention: live only (default) or 1–30 days. Assign technicians to their supervisors. Existing sharing sessions end if the policy changes.
3. On a technician's phone, sign in to the native app or open the web Workforce page, read the notice, grant foreground GPS permission, and press **Start location sharing**. Press **Stop sharing / clock out** before leaving work. On the native app, leaving the foreground stops collection; on web, hiding or leaving the Workforce page stops collection. No background permission or silent restart is used.
4. Supervisors see fresh locations on the private geographic plot, estimated accuracy, last update, property geofence status, and in-progress work orders assigned to the exact account username. The map is not a street basemap. An optional explicit OpenStreetMap link shares that location with the external provider. Configure property coordinates and radii using Property GPS settings.
5. The phone attempts a fresh fix approximately every 20 seconds; the supervisor view refreshes every five seconds. Locations older than 75 seconds are hidden and marked stale, and a session expires after three minutes without a fix or 12 hours total. Network failure may prevent immediate server confirmation of stopping; the local device stops collecting regardless. GPS can be inaccurate, spoofed, or unavailable indoors and is not proof of attendance or an emergency monitoring system.

Only authenticated named technicians can submit their own fixes, using a live session and acknowledged policy. Admins control supervisor assignments. Policy changes, sharing starts/stops, and location access are audited in Team access. The server rejects expired, stale and invalid fixes and rate-limits submissions. Optional history is deleted after its retention period (a periodic cleanup runs every minute); the live-only option stores only the current shift's latest position. Sign-out, account reset/removal, and policy disable revoke current sharing. Keep backups private; existing backups may still contain earlier fixes, and verified restore clears workforce history and active shifts. Coordinate sharing is not transferred to the AI service.

This release supports foreground tracking only. Confirm that your workplace notice, employee policies, and consent processes are appropriate before using real staff location data. Test with synthetic locations and real devices before deployment.

## Back up and update

The Docker service runs [backend/main.py](backend/main.py) and serves [static/](static/). The database and uploads live in `data/`. Keep that directory and `.env` together when moving an installation.

From the checkout, stop the service for a consistent backup. Store the resulting archive securely off the host because it includes credentials and property records.

```bash
docker compose stop building-brain
backup="../building-brain-$(date +%Y%m%d-%H%M%S).tar.gz"
sudo sh -c 'umask 077 && tar -czf "$1" .env data/' sh "$backup"
sudo tar -tzf "$backup" > /dev/null
docker compose start building-brain
```

After verifying the backup, update an existing Git checkout with

```bash
git pull --ff-only
docker compose up -d --build
docker compose ps
```

## Environment variables

See [`.env.example`](.env.example) for the full template generated by `scripts/setup.sh`.

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `ADMIN_PASSWORD` | Yes | — | Workspace administrator password (at least 12 characters in production) |
| `SECRET_KEY` | Yes | — | Session & token HMAC secret (at least 32 characters in production) |
| `COOKIE_SECURE` | Recommended | `false` (`true` in `.env.example`) | Set `true` behind HTTPS to mark cookies `Secure` and emit HSTS |
| `APP_ENV` | Recommended | `""` (`production` in Docker) | When `production`, enforces minimum secret/password lengths and blocks weak defaults |
| `ADMIN_TOTP_SECRET` | Recommended | `""` | Optional 32-char Base32 TOTP key for administrator 2FA |
| `DATA_DIR` | No | `./data` (`/app/data` in Docker) | SQLite database and uploaded attachment directory |
| `WORKSPACE_USERS` | No | `{}` | Optional JSON map of legacy PBKDF2-SHA256 `viewer` / `technician` accounts |
| `OPENAI_API_KEY` | No | `""` | Enables optional cited AI synthesis; omitted by default |
| `OPENAI_MODEL` | No | `gpt-4.1-mini` | OpenAI model used when `OPENAI_API_KEY` is configured |

## API endpoint summary

Canonical web and mobile routes served by [backend/main.py](backend/main.py) and [backend/access.py](backend/access.py) (see [FACILITYGUARD.md](FACILITYGUARD.md) for the `/api/facilityguard/*` operations module in `app/`):

| Area | Endpoints | Notes |
| --- | --- | --- |
| Health | `GET /health`, `GET /health/ready` | Unauthenticated SQLite readiness probe |
| Auth & team | `GET /api/session`, `POST /api/login`, `POST /api/logout`, `GET /api/team`, `POST /api/team/invite`, `POST /api/team/{name}/{action}`, `POST /api/enroll` | Persistent rate limiting on login/enrollment; admin-only team management |
| Properties & sync | `GET /api/sync`, `GET/POST /api/properties`, `PUT /api/properties/{pid}/location` | Transactional `workspace_sync` revision + GPS center/radius |
| Work orders & PM | `GET/POST /api/orders`, `PUT /api/orders/{oid}`, `PATCH /api/orders/{oid}/status`, `GET/POST /api/pm`, `POST /api/pm/{mid}/complete` | Optimistic status conflict checks (`409` on stale updates) |
| Assets, notes & docs | `GET/POST /api/assets`, `PUT /api/assets/{aid}`, `GET/POST /api/notes`, `GET /api/notes/{nid}/photo`, `GET/POST/DELETE /api/documents`, `GET /api/documents/{did}/download` | Property-scoped records and sandboxed file downloads |
| Knowledge & AI | `GET/POST /api/knowledge`, `PUT/DELETE /api/knowledge/{kid}`, `POST /api/ask` | Approved brand/model knowledge and source-grounded retrieval |

## Testing

[Automated checks](.github/workflows/web-mobile.yml) run on pushes and pull requests against `main`. Checks cover backend, FacilityGuard, property knowledge, snapshot recovery, and security regression tests (`pytest` & `unittest`), JavaScript syntax and geolocation logic (`node --check` & `node --test`), linting/static analysis (`ruff` & `bandit`), Compose configuration (`docker compose config`), and a Chrome workflow with a second client using the mobile API. Mobile builds also check TypeScript, export the iOS bundle, and build the Android APK. The browser test simulates the phone side. Use the [two-device check](#check-both-directions) on real hardware before field use.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [SECURITY.md](SECURITY.md), [CONTRIBUTING.md](CONTRIBUTING.md), and [CHANGELOG.md](CHANGELOG.md) for architecture, security policy, contribution guidelines, and release history.

## Building Brain 3.0 Connect roadmap

<details>
<summary>Explore planned team accounts, dispatch, messaging, and hosting</summary>

The following concept and plans describe future work.

![Building Brain 3.0 Connect — product roadmap concept](https://github.com/cuzzaintit321/building-brain/raw/8bfaae92ecb3466fc45a43693a4d4fb6045ea218/assets/cover.png)

### The connected platform

| Application | Intended users | Purpose |
| --- | --- | --- |
| Building Brain Mobile | Technicians and contractors | Field work, QR scanning, photos, inspections, messaging and offline access |
| Building Brain Desktop | Supervisors, managers and owners | Dispatch, team oversight, inventory, budgets, approvals and reporting |
| Building Brain Web | Authorized staff | Browser access to the shared management workspace |
| Building Brain Cloud | Entire organization | Shared authentication, records, synchronization, notifications and secure storage |
| Building Brain AI | Technicians and management | Property-specific, source-grounded building intelligence |

```mermaid
flowchart TD
    M["Mobile — technicians"] <--> C["Shared cloud API"]
    D["Desktop — supervisors"] <--> C
    W["Browser — management"] <--> C
    C <--> DB["Company and property records"]
    C <--> AI["Building knowledge and AI"]
    C <--> FS["Photos, manuals and documents"]
    C <--> N["Messaging and notifications"]
```

This is the planned 3.0 architecture. The existing self-hosted application uses FastAPI, SQLite and a responsive web interface; the cloud services shown above are not yet a production deployment.

### Building Brain Connect — workforce coordination

The company creates a workspace and invites employees. Managers assign jobs to authorized technicians, who receive assignments on mobile, update their status, record labor and materials, attach evidence and submit completion reports. Management sees shared job history and reviews or reopens work when necessary.

Planned capabilities:

- Company workspaces, invitations, individual employee accounts and property/team assignments.
- Work order dispatch, reassignment, priority, due dates, escalation and supervisor approval.
- Live activity feeds, completion records, technician workload, labor hours and materials.
- Before-and-after photos, signatures, timestamps and searchable audit history.
- Shared building knowledge and repair history across authorized team members.
- Reliable real-time synchronization, with offline queuing and conflict handling for field devices.
- Optional property recognition using GPS and explicit foreground workforce sharing; no tracking by default.

### Roles and permissions

| Role | Intended access |
| --- | --- |
| Owner / administrator | Company configuration, people, billing and all authorized properties |
| Regional / property manager | Assigned properties, budgets, reporting and operations |
| Maintenance supervisor | Assigned teams, dispatch, reviews and communications |
| Technician | Authorized properties, assigned work, equipment and knowledge |
| Contractor | Explicitly assigned work and necessary records |
| Resident / requester | Submit and track permitted maintenance requests |

Tenant isolation and role enforcement across every API, event, document and attachment are release requirements, not capabilities of the current single-workspace main branch.

### Example connected workflow

1. A supervisor creates a work order on the desktop and assigns a technician.
2. The technician receives a mobile notification, opens the job and scans an equipment QR code.
3. Building Brain presents the relevant asset, approved procedures, repair history and manuals.
4. The technician messages the supervisor if clarification or a part is needed.
5. The technician records the repair, labor, parts and photos, then submits the job.
6. The supervisor sees the completion, reviews evidence and approves or reopens the job.
7. The verified repair becomes part of the building's long-term knowledge.

### Building Brain Messaging

Planned secure communications between employees and supervisors, available in both desktop and mobile clients:

- Direct, two-way messaging between supervisors and technicians.
- Property, department and maintenance-team group conversations.
- Work-order-specific threads, keeping instructions and updates attached to a job.
- Photo, document and manual sharing with authorized recipients.
- Push notifications, unread counts, read receipts and searchable message history.
- Company announcements and high-priority maintenance alerts.
- Offline retry, message delivery status, notification preferences and retention controls.

Messaging requires authenticated real-time delivery, organization and conversation membership checks, attachment authorization and security tests. Urgent messages are not a substitute for established emergency response channels. [Track messaging development (#10)](https://github.com/cuzzaintit321/building-brain/issues/10).

### Product modules and feature roadmap

| Module | Target functionality | Status |
| --- | --- | --- |
| AI building intelligence | Approved brand/model knowledge, manual retrieval, cited answers, asset-specific repair history, plan annotations | Core retrieval available; advanced features planned |
| Work orders | Create, prioritize, assign, track, complete, approve, escalate, labor and evidence | Core available; connected approvals and workforce features planned |
| Asset management | Equipment registry, location, model, serial, warranties, QR/barcodes, lifecycle history, meter readings, replacement planning | Core available; advanced features planned |
| Preventive maintenance | Recurring schedules, checklists, PM templates, meter triggers, seasonal maintenance | Core scheduling available; advanced features planned |
| Inspections | Custom forms, scheduled checklists, pass/fail results, evidence and corrective work orders | Planned |
| Inventory and purchasing | Parts catalog, stock movements, work-order parts usage, suppliers, purchase orders, receiving and reorder alerts | Planned |
| Property management | Multiple properties, GPS recognition, buildings, floors, rooms, floor plans | Properties and GPS available; expanded hierarchy planned |
| Workforce and messaging | Individual accounts, team dispatch, activity feed, conversations and notifications | Connect API draft; messaging planned |
| Contractor management | Vendor records, assignments, insurance, licenses and optional RiskLatch integration | Planned |
| Safety and compliance | Approved procedures, safety records, incident reports, permits and audit exports | Planned |
| Financial management | Labor and material costs, maintenance budgets, capital planning and expense reports | Planned |
| Native mobile | Android/iOS, QR scanning, camera, inspections, voice notes, signatures, offline sync | Online work orders, equipment, preventive care and notes implemented. Other features planned |
| Desktop and reporting | Installable Windows/Linux/macOS client, KPIs, downtime, workload and scheduled reports | Responsive web interface available; native desktop and advanced reporting planned |
| Automation and integrations | Rules, reminders, escalation, API, webhooks, accounting, IoT, SMS/email and push | Planned |

### Building intelligence that stays with the property

Building Brain is designed to preserve institutional maintenance knowledge even when staff change. Each property builds an approved library of equipment brands and exact models, manufacturer manuals, plans, verified repairs, field notes and completed work-order resolutions.

A technician can select an asset and ask Brain for relevant source-grounded information. Answers should cite applicable records rather than invent repair instructions. This is retrieval-augmented knowledge, not training a separate AI model for every building. Safety-critical work requires verified procedures and qualified personnel.

### Technology and commercial architecture

| Layer | Current / planned technology |
| --- | --- |
| API | Python / FastAPI (canonical backend: `backend/main.py`) |
| Web interface | Existing responsive HTML/CSS/JavaScript and PWA |
| Mobile | React Native / Expo, Android and iOS (online preview) |
| Native desktop | Tauri, Windows/Linux/macOS (planned) |
| Database | SQLite currently; PostgreSQL for tenant-isolated SaaS (planned) |
| Realtime | Authenticated WebSockets and event delivery (planned) |
| Offline | Local SQLite, durable outbox and conflict resolution (planned) |
| Documents and media | Local mounted storage currently; tenant-scoped object storage planned |
| AI | Source-grounded retrieval with optional OpenAI Responses API |
| Deployment | Docker Compose currently; managed cloud deployment planned |
| Billing | Stripe subscriptions, trials and self-service onboarding (planned) |

### Proposed subscription model

Illustrative launch pricing only; not available for purchase and subject to customer validation.

| Plan | Proposed monthly price | Included users |
| --- | ---: | ---: |
| Solo | $29 | 1 |
| Small Business | $79 | 5 |
| Professional | $199 | 20 |
| Enterprise | $499+ | Custom |

### Development tracker

| Workstream | GitHub |
| --- | --- |
| Native mobile preview | [Android and iOS setup](mobile/README.md) |
| Inventory and purchasing | [#2](https://github.com/cuzzaintit321/building-brain/issues/2) |
| Inspections and corrective actions | [#3](https://github.com/cuzzaintit321/building-brain/issues/3) |
| Asset lifecycle and maintenance planning | [#4](https://github.com/cuzzaintit321/building-brain/issues/4) |
| SaaS security and native mobile integration | [#5](https://github.com/cuzzaintit321/building-brain/issues/5) |
| AI intelligence and reporting | [#6](https://github.com/cuzzaintit321/building-brain/issues/6) |
| Commercial release readiness | [#7](https://github.com/cuzzaintit321/building-brain/issues/7) |
| Company workspaces and supervisor oversight | [#8](https://github.com/cuzzaintit321/building-brain/issues/8) |
| Connect workforce API foundation | [Closed prototype #9](https://github.com/cuzzaintit321/building-brain/pull/9) |
| Secure workforce messaging | [#10](https://github.com/cuzzaintit321/building-brain/issues/10) |

### Commercial release gates

Before a public SaaS release: implement multi-tenant isolation and independently review permissions, invitations, MFA and operator-assisted recovery; validate real-time and offline workflows; add secure uploads, billing, monitoring, backups and restore drills; run Android/iOS and desktop device testing; complete security and accessibility reviews; and validate the product with pilot customers.

The draft Connect API provides technician authentication, property-scoped assignments, status updates and an admin activity endpoint. It has not been merged or verified as production-ready. The native preview uses the single-workspace API with named roles. No commercial availability is claimed.


</details>

## Commercial Licensing

Original proprietary material is reserved to Jason Paul Edwards. Commercial use, redistribution, resale and white-label licensing require prior written authorization and agreed licensing fees, except where existing licenses, applicable law or GitHub terms permit otherwise. Third-party materials retain their respective licenses.

For pricing and licensing inquiries, visit [jasonpauledwards.com](https://jasonpauledwards.com/). See [LICENSE](LICENSE) for applicable terms.

## Backup and recovery drill

Run from the repository root on the Docker host. Choose a private backup directory outside the repository. The archive contains sensitive records and referenced uploads. Keep it encrypted at rest and transfer a protected copy offsite. Keep configuration secrets separately. Pause document changes during capture. If any required file is missing the command fails.

```sh
(
  set -eu
  umask 077
  folder=$(mktemp -d "$HOME/building-brain-backup.XXXXXXXX")
  docker compose exec -T building-brain python - backup < snapshot.py > "$folder/snapshot.zip"
  python3 snapshot.py restore "$folder/snapshot.zip" "$folder/recovered"
  printf 'Verified snapshot in %s\n' "$folder"
)
```

Restore only trusted archives. Restoring a snapshot invalidates web and mobile sessions and pending invitations. Review restored accounts before reopening access. The restore command requires a new directory and checks file hashes, SQLite integrity and foreign keys. It leaves the live deployment alone. Run a separate isolated instance against the recovered directory before switching over. The recovery drill creates a plaintext copy, so protect that directory as carefully as the original data.
