# AtlasGuard

AtlasGuard is an AI-powered data-contract and change-impact platform in
development. It aims to help teams register and evolve API and data contracts,
understand downstream effects of changes, and use AI to explain those changes.

## Project status

**Implemented:** a Python 3.12 FastAPI foundation and a PostgreSQL-backed schema
registry that validates and versions OpenAPI and JSON Schema documents.

**Implemented:** a deterministic field-level diff for registered OpenAPI and
JSON Schema versions, with compatibility and severity assessments.

**Planned:** lineage graphs, broader change-impact analysis, and AI-generated
explanations. AI capabilities and lineage are not implemented yet.

## Local setup

Create a virtual environment and install development dependencies:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

Start PostgreSQL and configure its async SQLAlchemy URL (or set it in `.env`):

```powershell
$env:ATLASGUARD_DATABASE_URL = "postgresql+asyncpg://user:password@localhost:5432/atlasguard"
alembic upgrade head
uvicorn app.main:app --reload
```

The service is available at `http://127.0.0.1:8000`. Health checks are at
`/health` and `/api/v1/health`.

## Schema registry API

- `POST /api/v1/schemas` validates a document and creates its next version. The
  request includes `name`, `schema_type` (`openapi` or `json-schema`), and
  `document`; `description` is optional.
- `GET /api/v1/schemas` lists latest versions (supports `offset` and `limit`).
- `GET /api/v1/schemas/{name}` fetches the latest document.
- `GET /api/v1/schemas/{name}/versions` lists versions newest first.
- `GET /api/v1/schemas/{name}/versions/{version}` fetches one immutable version.
- `GET /api/v1/schemas/{name}/diff?from_version=1&to_version=2` returns
  field-level changes with JSON Pointer paths, compatibility, and severity.

Diffs label known contract-tightening changes (such as adding required fields,
removing properties, and changing types) as breaking. Changes the rules cannot
classify confidently are marked for review.

## Quality checks

```powershell
python -m pytest
python -m ruff check .
python -m mypy app
```