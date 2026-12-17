# API contract

Base path `/api/v1`. FastAPI serves the executable OpenAPI specification at `/openapi.json` and interactive docs at `/docs`.

| Method | Endpoint | Result |
| --- | --- | --- |
| GET | /health, /tasks, /providers, /datasets?task_id=... | Readiness, contracts, configured models, dataset manifest and train example |
| GET, POST | /projects | List projects or create a project with its initial prompt |
| GET | /projects/{id} | Project and experiment history |
| GET, POST | /projects/{id}/prompts | List immutable prompts or add a child |
| POST | /experiments | Freeze configuration and queue the worker, HTTP 202 |
| GET | /experiments/{id} | Progress, attempt budget, state and frozen metadata |
| GET | /experiments/{id}/rounds | Candidate status and selection decisions |
| GET | /experiments/{id}/evaluations?split=train | Summary with explicit denominators, optional split filter |
| GET | /evaluations/{id}/cases?offset=0&limit=24 | Paged case input, reference, raw output, score, and attempts |
| POST | /experiments/{id}/cancel | Request worker cancellation |
| POST | /experiments/{id}/lock | Freeze the engine-selected finalist |
| POST | /experiments/{id}/holdout | Queue one verification job, HTTP 202 |
| GET | /experiments/{id}/report | Completed paired holdout report |
| GET | /experiments/{id}/export?format=csv | CSV or JSON attachment, complete reports only |

Create a project with `{"name":"Support study","task_id":"ticket_classification"}`. The returned object contains `id` and `baseline.id`. To start a fixture experiment, post a JSON object such as the following using UUIDs from the project and dataset endpoints.

```json
{
  "project_id": "<project UUID>",
  "baseline_prompt_id": "<prompt UUID>",
  "dataset_id": "<dataset UUID>",
  "inference": {"provider": "fixture", "model": "fixture-standard"},
  "evolution": {"max_rounds": 2, "candidates_per_round": 2},
  "budget": {"max_provider_attempts": 120, "concurrency": 2}
}
```

The start result has `experiment_id`, `job_id`, and `state`. Send an `Idempotency-Key` header to deduplicate retried submissions. Reusing a key with a different payload returns 409. Lock and verification refer to their original result on repeat. Submit `{"resume":true}` to the holdout endpoint to requeue an incomplete verification with the same lock and remaining budget. The server never exposes holdout evaluations or direct case queries prior to completed verification. JSON export preserves exact prompt text. CSV escapes formula-like leading text for spreadsheet opening.

State advances from queued to evaluating_baseline, evolving, awaiting_lock, locked, verifying_holdout, and completed. Active phases can cancel or fail. Error bodies contain `error.code`, `error.message`, and `error.request_id`; schema validation adds safe field locations. Credentials and provider error bodies stay server-side.

Completed reports and JSON exports include `paired_cases`. Each row records a stable `case_key`, `baseline_passed`, `finalist_passed`, and the paired `outcome`. The `changed_cases` subset remains available. CSV export provides the aggregate metrics for each version.
