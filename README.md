# AtlasGuard

AtlasGuard is a Python 3.12 FastAPI service with an initial schema registry. It
accepts validated OpenAPI and JSON Schema documents, stores immutable versions
in PostgreSQL, and serves the latest or a selected version. Schema diffing,
lineage, impact analysis, AI, authentication, and integrations remain deferred.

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

## Quality checks

```powershell
python -m pytest
python -m ruff check .
python -m mypy app
```