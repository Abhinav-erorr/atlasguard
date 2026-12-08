# AtlasGuard

AtlasGuard is an AI-powered data-contract and change-impact platform. It
registers versioned OpenAPI and JSON Schema contracts, compares changes,
connects explicitly registered lineage, and traces breaking changes to
downstream contracts. An optional OpenAI-compatible provider can explain
analysis results with evidence citations.

## What works today

- Validated, immutable OpenAPI and JSON Schema versions stored in PostgreSQL.
- Deterministic field-level schema diffs with compatibility and severity
  assessments.
- Directed lineage registration, optional JSON Pointer field mappings, and
  transitive lineage queries.
- Impact analysis that follows mapped fields and returns the source diff
  evidence IDs behind every impacted schema.
- Evidence-cited AI explanations when configured; without a provider, the API
  returns a deterministic explanation and remains fully usable.
- Alembic migrations, an isolated SQLite-backed test suite, Docker Compose, and
  a sample end-to-end demo.

This is a small portfolio project, not a production-ready hosted service.
Compatibility results are deterministic heuristics, not a formal guarantee for
every OpenAPI or JSON Schema consumer. AI-generated prose should be reviewed; it
is constrained to cite analysis evidence but is not itself a compatibility
authority. External `$ref` schema documents are intentionally rejected, schema
documents are limited to 1 MB, and lineage is explicitly registered rather than
inferred. Production registry and lineage routes require a shared API key, but
there are no user accounts or tenant isolation; do not store sensitive contracts
or treat this as production-grade access control. When AI is configured,
schema-change evidence is sent to that provider.

The homepage walkthrough is a fixed, read-only sample. In production, the
contract and lineage APIs require `X-API-Key`; the public demo endpoint exposes
only the sample analysis. This is a simple portfolio-demo gate, not user
accounts, roles, or tenant isolation.

## Run the full demo with Docker

Requires Docker with Compose. The local Compose database credentials are for
development only.

```bash
docker compose up --build
```

In another terminal, install the HTTP client if it is not already available and
run the sample workflow:

```bash
python -m pip install httpx
python examples/demo.py
```

Open <http://localhost:8000> for the guided browser walkthrough. Click **Run
the guided demo** to see a fixed customer-to-invoice example and its impact.
This walkthrough is read-only. For the API workflow that actually registers
sample contracts and lineage, run `python examples/demo.py`; it creates unique
asset names on each run. OpenAPI docs are available at
<http://localhost:8000/docs>. Stop the services with `docker compose down`; add
`-v` only when you want to delete the local development database volume.

## Free portfolio deployment

The repository includes a Render Blueprint for the API and Docker image.
For a free portfolio instance, pair Render's free web service with a free Neon
PostgreSQL project rather than Render's free PostgreSQL: Render's free web
service sleeps after inactivity, and its own free PostgreSQL database expires
after 30 days. Neon free has monthly compute and storage quotas, so this is for
a small demo, not production data. See the [Render free plan limitations](https://render.com/docs/free)
and [Neon's free plan limits](https://neon.com/docs/introduction/plans).

1. Create a Neon project and copy its connection details. In Render, create a
   new Blueprint from this repository and branch; set the prompted
   `ATLASGUARD_DATABASE_URL` secret to the standard Neon connection string
   (including its SSL query parameters). AtlasGuard converts PostgreSQL URLs
   to its asyncpg driver format. Keep the password private. The Blueprint
   generates `ATLASGUARD_API_KEY`; save it securely.
2. Deploy the Blueprint. It builds the Dockerfile, runs database migrations,
   and starts the web service on Render's assigned port. Wait for `/health` to
   pass, then open the Render URL and run the read-only sample walkthrough.
3. Use `X-API-Key: <your key>` for registry and lineage APIs, including the
   **Authorize** control in `/docs`. The read-only homepage demo needs no key.
   Do not put the key in browser code or share it publicly.

Render's free service can take time to wake after inactivity. Free plan limits
and availability change, so confirm current provider terms before relying on
the deployment.

## Run locally

Requires Python 3.12 and PostgreSQL 16 or compatible. Create a virtual
environment, install the project, configure the database, and apply migrations:

```bash
python -m venv .venv
# Activate .venv using the command for your shell.
python -m pip install -e ".[dev]"
```

Copy `.env.example` to `.env`, set `ATLASGUARD_DATABASE_URL`, then run:

```bash
alembic upgrade head
uvicorn app.main:app --reload
```

Open <http://localhost:8000> to use the guided browser walkthrough, or
<http://localhost:8000/docs> to explore the API.

For local development without PostgreSQL, the tests use an isolated in-memory
SQLite database. Production and normal local service configuration require an
explicit `ATLASGUARD_DATABASE_URL`.

## API workflow

All routes are under `/api/v1`; the service also exposes `/health` and
`/api/v1/health`.

| Method | Route | Purpose |
| --- | --- | --- |
| `POST` | `/api/v1/schemas` | Validate a document and register its next version |
| `GET` | `/api/v1/schemas` | List latest versions (`offset`, `limit`) |
| `GET` | `/api/v1/schemas/{name}` | Fetch the latest version and document |
| `GET` | `/api/v1/schemas/{name}/versions` | List versions newest first |
| `GET` | `/api/v1/schemas/{name}/versions/{version}` | Fetch one immutable version |
| `GET` | `/api/v1/schemas/{name}/diff?from_version=1&to_version=2` | Compare two versions |
| `POST` | `/api/v1/lineage` | Register a directed dependency |
| `GET` | `/api/v1/lineage/{schema_name}` | List transitive downstream lineage |
| `GET` | `/api/v1/schemas/{name}/impact?from_version=1&to_version=2` | Trace diff evidence through lineage |
| `POST` | `/api/v1/schemas/{name}/explain` | Explain an impact analysis |
| `GET` | `/api/v1/demo` | Return the public, fixed, read-only sample analysis |

In production, schema and lineage routes require the shared `X-API-Key` header.
The homepage, health checks, API docs, and fixed demo remain public.

Register a JSON Schema contract (use `"openapi"` for an OpenAPI document):

```bash
curl -X POST http://localhost:8000/api/v1/schemas \
  -H "Content-Type: application/json" \
  -d '{
    "name": "customers",
    "schema_type": "json-schema",
    "document": {
      "$schema": "https://json-schema.org/draft/2020-12/schema",
      "type": "object",
      "properties": {"id": {"type": "string"}},
      "required": ["id"]
    }
  }'
```

Register the next version with the same name. To link a field to a downstream
contract, register both schemas and create an edge:

```bash
curl -X POST http://localhost:8000/api/v1/lineage \
  -H "Content-Type: application/json" \
  -d '{
    "upstream_name": "customers",
    "downstream_name": "invoices",
    "upstream_field": "/properties/id",
    "downstream_field": "/properties/customer_id",
    "relationship": "consumes",
    "description": "Invoice customer_id is sourced from Customer id."
  }'
```

Field mappings must provide both valid JSON Pointer paths or neither; paths are
checked against the latest registered documents when the edge is created. Impact
results contain `lineage_path` and evidence IDs that refer to the source change
details in the same response. `affected_fields` is populated only where every
traversed edge has a matching field mapping; `field_mapping_complete` is false
when the dependency is known but downstream fields cannot be precisely identified.
Changes outside mapped upstream paths do not propagate over a mapped edge.

## Optional AI explanations

Leave AI settings unset to receive deterministic explanations without any
external network call. For an OpenAI-compatible chat-completions service, set
`ATLASGUARD_AI_BASE_URL`, `ATLASGUARD_AI_API_KEY`, and `ATLASGUARD_AI_MODEL`.
The URL is the API base, such as `https://api.openai.com/v1`; the service appends
`/chat/completions`. `ATLASGUARD_AI_TIMEOUT_SECONDS` defaults to 20. Remote
providers must use HTTPS; HTTP is allowed only for local development hosts.
Incomplete settings produce a clear unavailable response rather than silently
pretending AI ran. Provider failures do not affect schema registration, diffs,
or impact analysis.

The explanation request body is `{"from_version": 1, "to_version": 2}`.
Configured responses are accepted only in the expected structured format and
both the summary and every finding must cite evidence IDs returned by
deterministic analysis.

## Development checks

```bash
python -m pytest
python -m ruff check .
python -m mypy app
```

GitHub Actions runs the same test, lint, and type-check commands on pushes and
pull requests.
