# PROMETHEUS

PROMETHEUS is Team 8's local Prompt Engineering lab. It compares an initial prompt with proposed variants on labeled tasks, preserves the decision trail, and verifies a user-locked finalist on a separate holdout split.

```mermaid
flowchart LR
  Web[Next.js workspace] --> API[FastAPI]
  API --> DB[(PostgreSQL)]
  Worker[Python worker] --> DB
  Worker --> Eval[Deterministic task evaluators]
  Worker --> Providers[Fixture or Gemini]
```

## Quick start with Docker Compose

Install Docker and the Compose plugin. Clone the repository over HTTPS or download the project ZIP from the [latest release](https://github.com/sanokiyo1029-sys/prometheus/releases/latest).

```sh
git clone https://github.com/sanokiyo1029-sys/prometheus.git
cd prometheus
docker compose up --build
```

Open [PROMETHEUS](http://localhost:3000) or [interactive API docs](http://localhost:8001/docs). Compose starts PostgreSQL, runs migrations and validates/seeds the datasets, and starts the API, worker, and web app. It binds the web and API ports to loopback. Use `docker compose down` to stop the services while keeping the database volume.

Choose **New project**, pick a benchmark, and start an experiment with **fixture-standard**. After selection, open **Final Report**, confirm and lock the finalist, and run holdout. Select a result in the paired case table to inspect the exact response. Use JSON export for the full case-by-case comparison or CSV for a version-level summary. **FIXTURE / SIMULATED** is fully local and uses predetermined model outputs to demonstrate the workflow.

## Native setup

Install Node 24, uv, Python 3.12–3.14, and PostgreSQL 17. Create a local database and database user with permission to create tables and write data. Start the following in three separate shells at the project root. Substitute your credentials and port into the database URL. In PowerShell use `$env:DATABASE_URL = 'postgresql+psycopg://prometheus:prometheus-local@127.0.0.1:5432/prometheus'` in both API and worker shells. In Bash use `export DATABASE_URL='postgresql+psycopg://prometheus:prometheus-local@127.0.0.1:5432/prometheus'`.

**API shell**

```sh
cd services/api
uv sync --locked
uv run alembic upgrade head
uv run python -m app.seed
uv run uvicorn app.main:app --host 127.0.0.1 --port 8001
```

**Worker shell**

```sh
cd services/api
uv run python -m app.worker
```

**Web shell**

```sh
cd apps/web
npm ci
npm run build
npm start -- --hostname 127.0.0.1
```

Open the UI at `http://localhost:3000`. For custom ports, set `WEB_ORIGIN` for the API and `NEXT_PUBLIC_API_ORIGIN` before building the web frontend.

## Live provider

Fixture mode is the default. To enable Gemini in Compose, copy `.env.example` to `.env` (`Copy-Item .env.example .env` in PowerShell or `cp .env.example .env` in Bash) and set `GEMINI_API_KEY` and `GEMINI_MODELS`. In a native launch, set those variables in both backend shells. Set `GEMINI_MODELS` to a comma-separated list of Gemini model IDs enabled for your account that support structured output. The live selector requires explicit per-run confirmation. The selected model receives the editable prompt and synthetic benchmark inputs, and the generator receives a bounded sample of train failures. Fees and quotas depend on the configured account and model. No live provider call was used for this delivery. [Gemini structured outputs](https://aistudio.google.com/docs/structured-output)

## Verification commands

```sh
cd services/api
uv run ruff check .
uv run pytest -q
uv run python ../../datasets/scripts/validate.py
```

For PostgreSQL integration tests use a separate, empty database. Point `DATABASE_URL` at that database, migrate it, set `RUN_POSTGRES_TESTS=1`, then run `uv run pytest -q`. PowerShell uses `$env:RUN_POSTGRES_TESTS = '1'`. Bash uses `export RUN_POSTGRES_TESTS=1`. Run without a competing worker on the test database. The integration suite seeds the dataset in its fixture.

```sh
cd apps/web
npm ci
npm test
npm run typecheck
npm run build
npx playwright install chromium
npm run e2e
```

Browser tests require the running application, worker, and database. For installed Chrome set `PROMETHEUS_BROWSER_CHANNEL=chrome`. To test a custom web origin set `PROMETHEUS_WEB_URL`.

The [GitHub verification workflow](.github/workflows/verify.yml) runs the PostgreSQL tests and then exercises the browser against the Compose stack. It uses fixture responses and requires no provider credentials.

## Layout

```text
apps/web/         Next.js workspace, typed client, frontend and browser tests
services/api/     FastAPI, provider adapters, worker, Alembic, backend tests
datasets/         Synthetic labeled cases, checksummed manifests, validator
docs/             Architecture, API, evaluation protocol, demo, handoff
compose.yaml      Local PostgreSQL, backend, worker, and web
```

## Scope and troubleshooting

- Ticket classification, order extraction, and grounded Q&A each contain 12 train, six validation, and six holdout cases. All 72 labels are synthetic drafts awaiting human review. Six holdout cases support a workflow demonstration. Generalization needs a larger, reviewed benchmark.
- The single trusted local workspace has no authentication. Public hosting, Ollama, cross-model reports, configurable token pricing, and manual finalist overrides are outside this delivery.
- A queued experiment needs a running worker pointed at the same database. Check `docker compose logs api worker db` or the native terminal output.
- A missing live model usually means the key or allowed model list is unset. Check local environment configuration and provider model availability. A failed live run may have consumed billed attempts before returning an error. Fixture and live reports are kept distinct.
- An incomplete holdout can resume with the same locked revision and remaining budget. Holdout results become visible only after complete verification. A directly connected local database administrator can read the cases.
- See [the demo](docs/DEMO.md), [API contract](docs/API_CONTRACT.md), [evaluation protocol](docs/EVALUATION_PROTOCOL.md), and [handoff](docs/HANDOFF.md) for details.
