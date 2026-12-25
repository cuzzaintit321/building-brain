# Contributing to Building Brain

Thank you for contributing to Building Brain. Please follow the setup, quality, and security guidelines below before opening a pull request.

## Local Development Setup

Requirements:
- Python 3.12+
- Node.js 22+
- Docker & Docker Compose plugin (for container/Compose validation)

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt ruff bandit pip-audit
```

## Verification Checks

Run all automated tests, linters, security checks, and Compose validation from the repository root before submitting a PR:

```bash
# Python tests (backend, property knowledge, FacilityGuard, MVP, and security hardening)
python -m pytest -q
python -m unittest -q test_snapshot.py

# JavaScript syntax and geolocation logic tests
node --check static/app.js && node --check static/team.js && node --check static/geolocation.js && node --check static/sw.js && node --check app/static/app.js
node --test tests/test_geolocation.cjs

# Linting, static security scan, and Compose validation
ruff check .
bandit -r app backend scripts snapshot.py -ll
pip-audit -r requirements.txt
docker compose config -q
```

For mobile work (inside `mobile/`):

```bash
cd mobile
npm install --no-audit --no-fund
npm run typecheck
```

## Engineering & Security Guidelines

- **Parameterized SQL only**: Never interpolate dynamic table names, column names, or user input into SQL strings; use `?` placeholders and static query mappings.
- **Path containment**: Validate upload/download paths using `Path.resolve().is_relative_to(...)` and reject symlinks and path separators.
- **Fail closed**: Never introduce hardcoded fallback secrets or weaken production secret checks.
- **Tests**: Add regression tests in `tests/` for bug fixes, permission boundaries, and validation logic.
- **Docs**: Keep `README.md`, `docs/ARCHITECTURE.md`, and `.env.example` synchronized with configuration or API changes.
