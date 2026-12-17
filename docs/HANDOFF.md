# PROMETHEUS handoff

Delivery date: 2026-12-17. This was initialized in an empty local workspace. Source distribution does not include a Git history.

| Milestone | Implemented and checked | Principal files |
| --- | --- | --- |
| P0 · Foundation | Native PostgreSQL cluster startup, initial Alembic migration, FastAPI health, separate worker and Next.js scaffold. Compose is supplied for local launch. | `compose.yaml`, `services/api/alembic/`, `services/api/app/db.py`, `apps/web/` |
| P1 · Task and data | Validated three manifests and seeded 72 draft synthetic cases. Verified strict parsing and evaluator edge cases. | `datasets/`, `app/seed.py`, `app/tasks.py` |
| P2 · Baseline | Checked project creation, immutable baseline, fixture evaluation, worker progress, raw evidence and metrics in PostgreSQL. Added Gemini REST adapter with mocked tests. | `app/main.py`, `app/worker.py`, `app/providers.py`, `app/metrics.py` |
| P3 · Evolution | Validated train-only feedback, selection, restart fencing, retry budget, cancellation, candidate rejections and preservation of eligible results when the budget runs out. | `app/evolution.py`, `app/worker.py`, `tests/test_postgres.py` |
| P4 · Verification | Checked lock and verify idempotency, resume of the original locked job, sealed direct-ID access, paired reports and JSON/CSV for all three tasks. | `app/main.py`, `tests/test_postgres.py` |
| P5 · Frontend | Reviewed rendered desktop arena and narrow report. Fixed mobile navigation wrapping and added an explicit case selection, filters, diff, and export controls. | `apps/web/app/`, `apps/web/components/` |
| P6 · Verification and demo | Ran a production web build, frontend tests, PostgreSQL integration suite and browser tests with the API and durable worker. | `apps/web/e2e/`, `apps/web/tests/`, `docs/DEMO.md` |

## Checks

- PostgreSQL 17.12 ran natively on loopback for verification. A fresh verification database applied `uv run alembic upgrade head`; `uv run alembic check` found no pending model changes. Seed command: `uv run python -m app.seed`.
- From `services/api`, `uv run ruff check .` passed. `uv run pytest -q` with `RUN_POSTGRES_TESTS=1` and the disposable PostgreSQL URL ran 33 passing tests. Coverage includes `test_strict_classification`, `test_scoring_edges`, `test_manifests`, `test_bad_manifest_or_cases`, `test_proposals_and_rank`, `test_gemini_adapter`, `test_full_workflow`, `test_no_improvement_and_single_holdout`, `test_budget_retains_best_complete_candidate`, `test_canceled_holdout_resumes_same_locked_job`, `test_error_retry_and_incomplete_scores`, `test_lease_recovery_persists_attempt_cap_and_cancellation`, and `test_relations_and_validation`.
- From `apps/web`, `npm run build` and `npm run typecheck` passed. `npm test` passed 3 tests covering the budget estimate, percentage display, and line diff.
- With Chrome and a running backend, `npm run e2e` passed 4 scenarios: complete workflow and export, no improvement, provider error, and cancellation persistence. The full fixture path observed 3/6 baseline and 6/6 finalist holdout passes and displayed a 50 percentage-point change. This value describes the simulated responses.

## Decisions and open items

- Labels are draft. The next team task is independent review by two members using the process in `EVALUATION_PROTOCOL.md`.
- Docker was unavailable on the verification machine. Native services and migrations were exercised. Docker Compose launch has not been executed here.
- The Gemini adapter was verified against mocked REST responses. No live call or authenticity claim was made. To validate live behavior, configure an approved Gemini model and credentials and run one explicitly enabled experiment.
- The local edition uses the engine-selected finalist and a single frozen provider/model per experiment. Ollama, manual finalist overrides, public hosting, and cross-model comparisons are deferred.

## GitHub refinement · 2026-12-18

- The completed report now shows all paired holdout cases with links to the exact baseline and finalist evidence. JSON includes the paired data. Existing CSV summaries keep their columns.
- The host API port is 8001 for Compose and native setup. The container API still listens on 8000.
- The GitHub workflow runs a fresh PostgreSQL migration and backend tests, then builds and tests the Compose stack with the fixture provider. Local delivery checks use the native services and the same browser tests.
