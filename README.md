# Room Rentals

Room Rentals is a React and TypeScript marketplace backed by FastAPI, SQLAlchemy and PostgreSQL. The application includes public discovery, tenant and landlord workspaces, and an administrative portal.

| Path | Contents |
| --- | --- |
| `frontend/src` | Pages, shared UI and API client |
| `frontend/tests` | Isolated Chromium journeys |
| `backend/app` | Routes, authorization, services, repositories and jobs |
| `backend/migrations` | Alembic revision history |
| `backend/tests` | Backend regression and measurement scripts |
| `docs` | Architecture references and synthetic screenshots |

## Local development

Use a developer-controlled database and a separate development signing key. Configure the local processes from [the backend sample](backend/.env.example) and [the frontend sample](frontend/.env.example). Keep provider secrets in the backend environment. Leave `VITE_API_BASE_URL` empty to use Vite’s local `/api` and `/health` proxy.

Run the backend from the repository root.

```powershell
Set-Location backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
```

Run the frontend in a separate terminal.

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev
```

## Verification and release

Run the backend test suite from `backend` with an isolated SQLite URL and a test-only signing key.

```powershell
$env:DATABASE_URL = 'sqlite:///:memory:'
$env:JWT_SECRET_KEY = 'isolated-test-suite-key-not-for-deployment'
$env:INVENTORY_LIFECYCLE_ENABLED = 'false'
$env:STRICT_PUBLICATION_ENABLED = 'false'
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider
```

Run `npm.cmd test` and `npm.cmd run build` from `frontend`. For browser regression, build with an empty `VITE_API_BASE_URL`, point `CHROMIUM_EXECUTABLE` at a local Chromium binary, and run the scripts in `frontend/tests`. They use loopback API fixtures.

Use the B1 and C1.9 reports for PostgreSQL lineage, backups and release rehearsal. The current revision is `20261209_02`. Activation of strict publication and inventory lifecycle changes requires separate approval. [B1 pilot readiness](phase-b1-backend-architecture-completion-report.md) · [C1.9 release checklist](phase-c1-9-integration-optimisation-completion-report.md)
