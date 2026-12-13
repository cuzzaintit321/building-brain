# Building Brain

Manage maintenance in a browser and take the same work orders into the field on Android or iOS. Both clients use one self-hosted FastAPI service and one SQLite database.

| Web workspace | Native mobile preview |
| --- | --- |
| Create properties, register equipment and assign work orders | Switch properties, find equipment and start or complete orders |
| Schedule preventive maintenance and review field activity | Check upcoming tasks, mark work done and add field notes |
| Upload photos and manuals, manage approved knowledge and ask questions | Search the current property's orders, assets, schedules and notes |

[Deploy the web workspace](#deploy-the-web-workspace) · [Connect a phone](mobile/README.md) · [Android preview builds](https://github.com/cuzzaintit321/building-brain/actions/workflows/web-mobile.yml)

**Current scope** — One administrator, one workspace and an online connection. Choose **Connect phone** in the web workspace to find the server address. Both clients check for changes every five seconds while active. Live messaging, individual technician logins and offline editing are planned. The mobile client is a development preview. There is no app store release.

## Deploy the web workspace

Install Docker with the Compose plugin and Git. For a fresh checkout run

```bash
git clone https://github.com/cuzzaintit321/building-brain.git
cd building-brain
sh scripts/setup.sh
```

The setup script generates a private `.env` with a random `ADMIN_PASSWORD`, a separate signing secret and secure HTTPS cookies. Existing files are left intact. Read the password locally and keep it private. For a new installation, prepare the data directory and start the web service.

```bash
sudo install -d -m 750 -o 10001 -g 10001 data
docker compose up -d --build
docker compose ps
```

The service listens on port 8124. Test through your HTTPS reverse proxy. The Compose file publishes port 8124 on the host. Restrict access to trusted clients. For phones, configure a trusted HTTPS reverse proxy, keep `COOKIE_SECURE=true` and recreate the container with `docker compose up -d`. Use the same HTTPS origin in the browser and the native app. Keep the server private. The single-admin preview lacks individual access controls and login rate limiting.

For an existing installation, back up `.env` and `data/` before updating. Preserve those files, pull the code and run `docker compose up -d --build`. The mobile status controls require this updated backend.

## Included and working

- Responsive Android/desktop interface, installable PWA shell
- Password-protected single-admin workspace (signed session cookie)
- Separate properties and equipment inventory with location/serial/warranty data
- Work order creation, editing, prioritization, assignment, completion
- Scheduled preventive maintenance; completing tasks advances next due date
- PDF, DOCX, TXT, Markdown searchable document upload, download and deletion
- Asset/field note search with attributed excerpts even **without** an AI key
- Optional OpenAI Responses API synthesis constrained to source excerpts and citations
- Field technician notes with photos (camera/file upload)
- SQLite persistence stored in mounted `data/` directory
- Sample demo property and sample data (replace with verified property records)

**Optional AI:** Add `OPENAI_API_KEY` to `.env`. The key is sent from your server to OpenAI only for `/api/ask` requests with matched source excerpts; uploaded files remain in local storage unless relevant snippets are included in an AI request. By default the app returns matched excerpts locally instead. Upload only documents you are authorized to use. The assistant does not know your property unless you enter its data.

**Important security & operational boundaries:** This is a development MVP, not a safety-certified CMMS. Use verified plans and qualified personnel for electrical isolation, confined spaces, gas systems, and emergency shutoffs. Single-admin sign-in has no brute-force protection, password reset, audit trail, or role permissions. PWA shell caches layout files, not authenticated API data; offline record editing is not supported. The app does not scan QR codes or interpret CAD natively yet. It is not fully multi-tenant SaaS.

## Manage / backup

```bash
docker compose logs -f building-brain
docker compose down
# Back up data/ while app is stopped or use SQLite's online backup API.
tar czf building-brain-data-backup.tar.gz data/
```

### Planned next upgrades
- Verified QR asset labels + scanner
- PDF viewer with source page citation and plan annotations
- Multi-user access and roles, SSO / MFA, audit logs
- PM templates, analytics, asset-history timeline, alerts
- Object storage and multi-tenant PostgreSQL SaaS deployment


## Property GPS recognition

Use **Property GPS settings** in the sidebar (or mobile More menu) to save the property's center latitude, longitude and geofence radius (25–2000 meters). You can use your device's current location to populate the center, or enter coordinates manually. Existing property records are migrated automatically without adding fake coordinates.

Select **Detect property** to find the matching property. A single high-confidence match switches to its overview; overlapping or uncertain matches require confirmation. Inaccurate or out-of-range locations never switch properties. Enable automatic detection on sign-in/opening the app in GPS settings if desired; the preference stays on the current browser. Browser geolocation requires HTTPS, user permission and a compatible device. Indoor GPS and circular boundaries are approximate, so manually confirm questionable results. No continuous tracking, location history, external geocoding, or live technician location upload is implemented. Only explicitly saved property centers are sent to the backend. The separate legacy `app/` implementation is unchanged; Docker uses `backend/main.py` and `static/`.

Run the location matching unit tests with `node --test tests/test_geolocation.cjs`.

## Train a property: brand and model knowledge

Open **Property Knowledge** (mobile: More) to see the brand registry automatically assembled from equipment manufacturers and model numbers. Add lessons using **Teach Brain**, either in the library or directly from an equipment record. Record the brand, exact model, equipment category, type, content and source (manual title/page, verified repair record, manufacturer document, etc.). New lessons are drafts until marked approved with a source. Edit or remove lessons at any time. No manufacturer or repair facts are pre-populated.

Ask Brain can now retrieve approved property knowledge and completed work-order resolutions in addition to existing documents, assets and field notes. Choose an asset in the AI screen to prioritize its exact model and associated repairs. Model-specific knowledge without an asset is matched only when an exact model identifier appears in the question. Brand-level knowledge is not a substitute for model-specific instructions; check manufacturer documentation. Records are scoped to the selected property; this is retrieval-augmented memory, not model-weight training. Raw manuals are still searchable property-wide, and AI must verify applicability to the selected model. No automatic internet scraping or independent source verification is performed.

The knowledge table is created automatically on existing databases. Test the Docker backend with `pytest -q tests/test_property_knowledge.py` (install requirements-dev.txt first).

## Building Brain 3.0 Connect roadmap

The following concept and plans describe future work.

![Building Brain 3.0 Connect — product roadmap concept](https://github.com/cuzzaintit321/building-brain/raw/8bfaae92ecb3466fc45a43693a4d4fb6045ea218/assets/cover.png)

## The connected platform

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

## Building Brain Connect — workforce coordination

The company creates a workspace and invites employees. Managers assign jobs to authorized technicians, who receive assignments on mobile, update their status, record labor and materials, attach evidence and submit completion reports. Management sees shared job history and reviews or reopens work when necessary.

Planned capabilities:

- Company workspaces, invitations, individual employee accounts and property/team assignments.
- Work order dispatch, reassignment, priority, due dates, escalation and supervisor approval.
- Live activity feeds, completion records, technician workload, labor hours and materials.
- Before-and-after photos, signatures, timestamps and searchable audit history.
- Shared building knowledge and repair history across authorized team members.
- Reliable real-time synchronization, with offline queuing and conflict handling for field devices.
- Optional property recognition using GPS; no continuous employee location tracking by default.

### Roles and permissions

| Role | Intended access |
| --- | --- |
| Owner / administrator | Company configuration, people, billing and all authorized properties |
| Regional / property manager | Assigned properties, budgets, reporting and operations |
| Maintenance supervisor | Assigned teams, dispatch, reviews and communications |
| Technician | Authorized properties, assigned work, equipment and knowledge |
| Contractor | Explicitly assigned work and necessary records |
| Resident / requester | Submit and track permitted maintenance requests |

Tenant isolation and role enforcement across every API, event, document and attachment are release requirements, not capabilities of the current single-admin main branch.

### Example connected workflow

1. A supervisor creates a work order on the desktop and assigns a technician.
2. The technician receives a mobile notification, opens the job and scans an equipment QR code.
3. Building Brain presents the relevant asset, approved procedures, repair history and manuals.
4. The technician messages the supervisor if clarification or a part is needed.
5. The technician records the repair, labor, parts and photos, then submits the job.
6. The supervisor sees the completion, reviews evidence and approves or reopens the job.
7. The verified repair becomes part of the building's long-term knowledge.

## Building Brain Messaging

Planned secure communications between employees and supervisors, available in both desktop and mobile clients:

- Direct, two-way messaging between supervisors and technicians.
- Property, department and maintenance-team group conversations.
- Work-order-specific threads, keeping instructions and updates attached to a job.
- Photo, document and manual sharing with authorized recipients.
- Push notifications, unread counts, read receipts and searchable message history.
- Company announcements and high-priority maintenance alerts.
- Offline retry, message delivery status, notification preferences and retention controls.

Messaging requires authenticated real-time delivery, organization and conversation membership checks, attachment authorization and security tests. Urgent messages are not a substitute for established emergency response channels. [Track messaging development (#10)](https://github.com/cuzzaintit321/building-brain/issues/10).

## Product modules and feature roadmap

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

## Building intelligence that stays with the property

Building Brain is designed to preserve institutional maintenance knowledge even when staff change. Each property builds an approved library of equipment brands and exact models, manufacturer manuals, plans, verified repairs, field notes and completed work-order resolutions.

A technician can select an asset and ask Brain for relevant source-grounded information. Answers should cite applicable records rather than invent repair instructions. This is retrieval-augmented knowledge, not training a separate AI model for every building. Safety-critical work requires verified procedures and qualified personnel.

## Technology and commercial architecture

| Layer | Current / planned technology |
| --- | --- |
| API | Python / FastAPI (canonical backend: `backend/main.py`) |
| Web interface | Existing responsive HTML/CSS/JavaScript and PWA |
| Mobile | React Native / Expo, Android and iOS (prototype) |
| Native desktop | Tauri, Windows/Linux/macOS (planned) |
| Database | SQLite currently; PostgreSQL for tenant-isolated SaaS (planned) |
| Realtime | Authenticated WebSockets and event delivery (planned) |
| Offline | Local SQLite, durable outbox and conflict resolution (planned) |
| Documents and media | Local mounted storage currently; tenant-scoped object storage planned |
| AI | Source-grounded retrieval with optional OpenAI Responses API |
| Deployment | Docker Compose currently; managed cloud deployment planned |
| Billing | Stripe subscriptions, trials and self-service onboarding (planned) |

## Proposed subscription model

Illustrative launch pricing only; not available for purchase and subject to customer validation.

| Plan | Proposed monthly price | Included users |
| --- | ---: | ---: |
| Solo | $29 | 1 |
| Small Business | $79 | 5 |
| Professional | $199 | 20 |
| Enterprise | $499+ | Custom |

## Development tracker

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

Before a public SaaS release: implement and test tenant isolation, role permissions, invitations, MFA and account recovery; validate real-time and offline workflows; add secure uploads, billing, monitoring, backups and restore drills; run Android/iOS and desktop device testing; complete security and accessibility reviews; and validate the product with pilot customers.

The draft Connect API provides technician authentication, property-scoped assignments, status updates and an admin activity endpoint. It has not been merged or verified as production-ready. The native preview uses the current single-admin API. No commercial availability is claimed.

---

## Commercial Licensing

Original proprietary material is reserved to Jason Paul Edwards. Commercial use, redistribution, resale and white-label licensing require prior written authorization and agreed licensing fees, except where existing licenses, applicable law or GitHub terms permit otherwise. Third-party materials retain their respective licenses.

For pricing and licensing inquiries, visit [jasonpauledwards.com](https://jasonpauledwards.com/). See [LICENSE](LICENSE) for applicable terms.
