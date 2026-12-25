# Building Brain operator guide

## Release scope

Use one installation and data volume per organization on a private network or VPN. Everyone in a workspace can read every property and download. Do not use the property selector to separate customers. The web and native clients need a connection. Billing is a disabled-by-default, test-mode-only pilot for one installation; it does not support shared-service tenants, subscription entitlements, reconciliation or live charges. Store-signed mobile apps are not distributed.

## Billing pilot status and release blockers

The authenticated `/billing` page and `/api/billing/*` endpoints require an administrator. When enabled, the API accepts only Stripe test-mode secret keys, requires a configured HTTPS origin and prices, verifies signed test webhooks, and records recognized events idempotently for the current isolated workspace. Status is read from Stripe; webhooks do not grant access or change entitlements. Use mocked Stripe responses in automated tests. Do not configure live keys, provision live products, or enable billing in production.

This is not commercial billing readiness. Remaining blockers include reviewed tenant provisioning and isolation across all records, uploads and API routes; role and account lifecycle review; subscription entitlement and cancellation behavior; webhook reconciliation and operational monitoring; privacy/security and accessibility reviews; restore/recovery validation; and customer pilot acceptance. The original billing PR #14 remains open and is not a release approval.

## Optional dedicated customer instance

From the source checkout on a Linux Docker host, prepare one private installation per company. Use a different name and unused port for each. This command copies the current runtime, generates unique secrets and writes a loopback-only Compose project under your home directory. It does not start containers, register DNS, configure TLS or charge anyone.

```sh
python3 scripts/provision.py north --port 18124
cd "$HOME/building-brain-instances/north"
sudo install -d -m 750 -o 10001 -g 10001 data
```

Enroll the administrator authenticator using this directory's .env as described below. Start Compose here, point a private HTTPS hostname at 127.0.0.1:18124 and run the checks below using that port. Keep the parent directory private. Updates to the source checkout do not change copies. To upgrade a copy, back up first and refresh backend, static, requirements.txt, Dockerfile and snapshot.py from the reviewed version. Preserve .env, data, workspace.json and the instance-specific Compose mapping. Review Compose changes separately.

## Prepare or upgrade

1. Back up the existing configuration, database and uploads. Record the running commit. Complete the recovery drill in the README on a separate path. Do not test on live property records.
2. For a new copy, run `sh scripts/setup.sh`. Keep the generated .env private. Add ADMIN_TOTP_SECRET to a trusted authenticator as a manual time-based key with six digits and a 30-second interval. Store an encrypted recovery copy separately. Keep server and device clocks synchronized.
3. Existing .env files are preserved. Before enabling MFA, update mobile clients or use the web interface. Generate a unique key locally with `python3 -c 'import base64,secrets; print(base64.b32encode(secrets.token_bytes(20)).decode())'` in a private terminal. Enroll it, then set ADMIN_TOTP_SECRET in .env. Keep COOKIE_SECURE=true behind HTTPS. Existing WORKSPACE_USERS accounts remain password-only. Migrate each by removing its legacy entry, recreating the service and inviting that name. Never reuse a name for another person.
4. Follow the README Docker instructions. Use a dedicated hostname, checkout, Compose project, loopback port, secrets, data directory and backup location per customer. Never share writable mounts. Keep the reverse proxy private and configure a request size limit. Only accept trusted documents. The built-in format checks do not scan for malware.
5. Run `docker compose up -d --build --wait`. Check `curl -fsS http://127.0.0.1:8124/health/ready` and the HTTPS address. Configure external alerts for failures. Confirm a fresh administrator login and a test work order on both devices before inviting users. Wait for the next authenticator code between logins. All pre-upgrade sessions must sign in again.

## Manage people

Open **Team access** on desktop or visit /static/team.html on your workspace after signing in as administrator. Pick a viewer or technician. Verify identity and send the invitation privately. Never post secrets in issue trackers. Invitations expire in 30 minutes and work once. The invitee opens **Accept an invitation or reset access** in a browser, pastes the code, chooses a unique password and adds the displayed private key to a time-based authenticator. Use the same account on mobile.

For a lost device or forgotten password, verify identity separately. Choose **Reset access** to immediately revoke all sessions, the old password, authenticator and prior invitations. Deliver the new code privately. **Remove** ends access without deleting property records. Team access lists the last 30 administrative changes. For administrator recovery the host operator must rotate ADMIN_PASSWORD, ADMIN_TOTP_SECRET and SECRET_KEY, recreate the container and verify sign-in. Rotating SECRET_KEY signs out all clients.

## Recovery and rollback

Protect snapshots like passwords. They contain authenticator keys, account hashes, property records and attachments. The snapshot restore command clears sessions and outstanding invitations. Before bringing a restored workspace online, compare its members with current authorized staff, remove departed users, reset affected credentials and renew any invitations. Restoring earlier data can reverse account removals. Keep the restored instance isolated until reviewed. For rollback use the saved revision with its matching pre-upgrade backup in a fresh directory. Preserve newer records separately for reconciliation.

## Acceptance checks

Run in a clean environment from the project root.

```sh
python -m pip install -r requirements.txt pytest playwright
python -m pytest -q
node --check static/app.js && node --check static/team.js
node --test tests/test_geolocation.cjs
python tests/browser_sync.py
(cd mobile && npm install && npm run typecheck && npx expo export --platform ios --platform android)
```

The browser check uses Chrome or a Chromium executable selected with CHROMIUM_PATH. Run the native Android build in GitHub Actions. Test the updated apps on physical devices before distribution. Verify proxy and backup behavior on the intended host. Public multi-customer service still requires tenant provisioning and isolation, production billing lifecycle controls, monitoring, privacy and security review, accessibility checks and pilot acceptance. CI tests use mocked Stripe responses only; they do not contact Stripe.
