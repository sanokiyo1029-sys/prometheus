# PROMETHEUS — System Architecture & Engineering Blueprint

**Autonomous Prompt Evolution & AI Reliability Engine**\
**Course:** Prompt Engineering (PE) Mini Project — Team 8\
**Status:** Proposed v1.0 architecture for a four-member academic project.

## 1. Executive summary

PROMETHEUS transforms a user's initial natural-language instruction into a tested, versioned prompt. It runs the original and proposed instructions against labeled examples, diagnoses errors, generates targeted improvements, measures their results, selects the best eligible candidate, and verifies it on unseen examples. Every result has traceable evidence.

**Research question:** Can evaluation-driven prompt evolution improve task success and structured output reliability over a human-written baseline under matched conditions?

**Hypothesis:** Failure-driven edits may improve accuracy and formatting without unacceptable resource overhead. A worse result or a tie is also scientifically valid.

**Differentiation:** An ordinary prompt rewriter returns a nicer-looking instruction. PROMETHEUS creates an auditable experiment with explicit labels, controlled selection, version lineage, and an independent final test. It does not claim the general method is novel research or universally reliable.

**Viva one-liner:** PROMETHEUS is a closed-loop prompt engineering system that automatically generates, evaluates, and selects candidate prompts using labeled tests, then verifies the chosen version against unseen examples.

## 2. Scope

| Actor | Main responsibility |
|---|---|
| Prompt engineer / student | Choose a task, write a baseline, optimize and export the tested prompt |
| Evaluator | Inspect versions, case-level results, scoring and configuration |
| Faculty / judge | Observe the live demo and assess measurable evidence |

### MVP requirements

1. Projects, tasks, dataset manifests and experiment configuration.
2. Three measurable task datasets; 24 reviewed synthetic examples each.
3. Prompt editor, immutable version history, text diff and rationale.
4. Gemini live provider; optional Ollama; explicitly synthetic fixture provider.
5. Baseline and candidate evaluations with deterministic scores and raw evidence.
6. Autonomous, bounded, failure-driven prompt evolution and selection.
7. Explicit finalist lock and sealed final holdout test.
8. Analytics: pass counts, schema validity, failure distribution, latency and token usage when available.
9. Durable jobs, progress, cancellation, error handling and persistent history.
10. Final report and tested-prompt JSON/CSV export.
11. Local demo with no paid API requirement using a visibly labeled fixture mode.

### Defer

Multi-user hosting, Google login, custom dataset authoring, paid billing, vector search, RAG, model-weight fine-tuning, judge-model scoring, agent swarms and distributed orchestration. Do not introduce Redis, Kafka, Kubernetes or extra microservices for the MVP.

## 3. Technology and deployment

| Layer | Selected stack | Reason |
|---|---|---|
| Web | Next.js, TypeScript, Tailwind CSS | Typed, accessible and responsive application |
| Charts | Recharts or accessible equivalent | Visualize actual metrics |
| API | FastAPI, Python, Pydantic | Validation and deterministic evaluators |
| Storage | PostgreSQL, SQLAlchemy, Alembic | Relational integrity, migrations and evidence |
| Worker | Separate Python process using PostgreSQL durable jobs | Slow provider requests do not block the API; no extra queue dependency |
| Providers | Gemini API, optional Ollama, fixture adapter | Replaceable model integration |
| Local infrastructure | Docker Compose | Repeatable team setup |
| Quality | pytest, frontend tests, Playwright | Validate scoring, contracts and browser flows |

Pin compatible versions and commit lockfiles. Model identifiers, quotas, rates and provider capabilities are configuration, not hardcoded claims about future APIs. PostgreSQL is canonical; Supabase may host the same schema later. Local first, trusted single workspace. Before public deployment add real authentication, per-project authorization, TLS, quotas and security review.

```mermaid
flowchart LR
    U[Student or evaluator] --> WEB[Next.js frontend]
    WEB -->|REST API and progress polling| API[FastAPI]
    API -->|Projects and job enqueue| DB[(PostgreSQL)]
    WORKER[Python worker] -->|Claim jobs and persist evidence| DB
    WORKER --> ENGINE[Prompt evolution engine]
    ENGINE --> EVAL[Deterministic evaluators]
    ENGINE --> PROVIDER[Provider adapter]
    PROVIDER --> GEM[Gemini API]
    PROVIDER --> OLL[Ollama optional]
    PROVIDER --> FIX[Fixture — synthetic]
```

- Frontend :3000, API :8001 on the host, and database :5432 on the local network. The worker shares the backend package. Do not expose the database unnecessarily.
- Browser never calls provider APIs or DB. Provider keys live only on backend environment.
- API performs input validation, persistence and job creation. Worker handles long calls and aggregates evidence.
- Configure CORS only for frontend origin or use an origin-preserving proxy.
- If Ollama runs outside Docker, document actual reachable host rather than assuming container localhost.

### Repository structure

```text
prometheus/
  apps/web/
    app/                # projects, lab, arena, report routes
    components/         # prompt editor, diff, evidence, charts
    lib/                # typed client, errors, formatting
    tests/
  services/api/
    app/
      main.py
      config.py
      api/v1/
      db/
      schemas/
      providers/        # base, gemini, ollama, fixture
      tasks/            # input/output contracts and renderer
      evaluation/       # parser, scorer, metrics, failure codes
      evolution/        # generator, selector, budget, orchestrator
      jobs/             # claims, leases, worker CLI, cancellation
      reporting/
    alembic/
    tests/
    pyproject.toml
  datasets/
    source/             # reviewed synthetic labeled cases
    manifests/          # dataset version, hash, split rules
    scripts/
  e2e/
  docs/
    ARCHITECTURE.md
    EVALUATION_PROTOCOL.md
    API_CONTRACT.md
    DEMO.md
    HANDOFF.md
  compose.yaml
  .env.example
  .gitignore
  README.md
```

## 4. Task and dataset architecture

Each registered task has a versioned input schema, output schema, evaluator and reference labels. Use synthetic cases only, reviewed by two team members; no personal/customer data.

| Task ID | Input | Output | Strict case pass |
|---|---|---|---|
| ticket_classification | Support message | JSON category enum: billing, technical, account, other | Schema valid AND exact category |
| order_extraction | Message describing synthetic order | JSON order_id, quantity, issue_type; explicit null for absent values | Schema valid AND all normalized fields match |
| grounded_qa | Passages with IDs + question | JSON answer and evidence_ids; insufficient-information sentinel if unanswerable | Schema valid AND normalized answer within approved aliases AND evidence IDs equal an approved set |

Grounded QA deliberately uses checkable short answers, not arbitrary generative prose or web retrieval. Examples of contract (illustrative, not measurements):

| Input | Expected |
|---|---|
| I was charged twice for renewal. | {"category":"billing"} |
| Order A104: two items damaged. | {"order_id":"A104","quantity":2,"issue_type":"damaged"} |
| Passage A: workshop opens 9:30 AM. When does it open? | {"answer":"9:30 AM","evidence_ids":["A"]} |

### Splits and methodology

Per task: **12 TRAIN + 6 VALIDATION + 6 HOLDOUT = 24**; 72 total. Stratify by category and difficulty; include missing fields, ambiguous cases, formatting pitfalls, unanswerable questions and synthetic instruction-like distractors. Avoid near-duplicates across splits. Assign stable IDs, deterministic split seed if randomized, dataset version and SHA-256 manifest of canonical content.

- **Train:** individual failures may be supplied to generator.
- **Validation:** rank candidates by aggregate score only; do not expose individual validation examples, labels or outcomes to mutation logic.
- **Holdout:** hidden from ordinary evaluation endpoints and generator until finalist lock and final verification. Never used for selection.

Store holdout cases in DB with server-enforced split filtering. A local developer with direct database access can inspect them, so describe this as evaluator-sealed rather than cryptographically secret. Do not repeatedly tune on the same revealed holdout.

```json
{
  "case_key": "tc-001",
  "task_id": "ticket_classification",
  "dataset_version": "1.0",
  "split": "train",
  "input": {"message":"I was charged twice for renewal."},
  "reference": {"category":"billing"},
  "tags": ["double_charge","standard"],
  "source": "synthetic_reviewed"
}
```

Seed validator rejects duplicate IDs, incorrect split counts, unknown labels/fields, invalid reference types, orphan evidence IDs and mismatched manifest. Normalize case/whitespace where appropriate with explicit rules; never silently coerce incorrect values into a pass. Label seed cases accurately and review before reporting experimental conclusions.

## 5. Prompt contract and evolution

### Fixed vs evolving inputs

- **Fixed envelope:** server-owned role boundary, output-only instruction and text-is-data rule.
- **Editable instruction:** objective, constraints, ambiguity guidance, allowed examples and concise formatting guidance.
- **Case payload:** serialized as a structured data field; never interpolate arbitrary inputs into system text.
- **Fixed output schema:** same for baseline and all candidates.
- **Frozen model settings:** provider/model, temperature, token cap and optional supported seed. Record actual parameters. Low temperature does not imply determinism.

Only the editable instruction evolves. If structured-output configuration is supported by the provider, apply it identically to both baseline and candidates.

```mermaid
flowchart TD
    A[Freeze baseline, model, dataset and policies] --> B[Evaluate baseline train + validation]
    B --> C[Analyze train failures]
    C --> D[Generate bounded candidate prompts]
    D --> E[Validate candidate length, format and uniqueness]
    E --> F[Evaluate candidates on same train + validation]
    F --> G[Select validation champion]
    G --> H{Stop or max rounds?}
    H -->|No| C
    H -->|Yes| I[User locks finalist]
    I --> J[Evaluate baseline and finalist on holdout]
    J --> K[Final report and export]
```

### Candidate generator

Send task brief, immutable output schema, current champion and a bounded sample of train failures: relevant case IDs, sanitized input, expected label, observed output and machine failure codes. Allowed mutation strategies: clarify label boundaries, enforce format, handle missing values, resolve ambiguity, add permitted train examples, simplify contradictory wording. Never send validation or holdout details; prohibit mapping case IDs to labels, changing task/schema, bypassing safety or executing tools.

Require strict generator JSON:

```json
{
  "candidates": [{
    "instruction": "Classify the message ...",
    "strategy": "clarify_ambiguity",
    "rationale": "Train errors suggest overlapping billing and account meanings.",
    "targeted_failure_codes": ["wrong_label"]
  }]
}
```

Cap count, text length (e.g. 4000 characters), and rationale. Reject malformed, duplicate-normalized, unchanged or oversized candidates; limit retry. Rationale is a hypothesis about intended improvement, not proven causality.

### Reference algorithm

```text
freeze_run()
baseline = persist_initial_prompt_version()
evaluate(baseline, TRAIN, VALIDATION)
champion = baseline

for round in 1..max_rounds:
    check budget, cancellation, deadline and perfect-score stop
    feedback = analyze_train_failures(champion)
    raw_candidates = generate_candidates(champion, feedback, task_contract)
    candidates = validate_and_deduplicate(raw_candidates)
    for candidate in candidates:
        persist immutable version with parent and rationale
        evaluate(candidate, TRAIN, VALIDATION)
    eligible = complete_comparable_candidates(candidates)
    best = rank_using_validation(eligible + champion)
    if best.strict_pass_count <= champion.strict_pass_count:
        break  # default stop on stagnation
    champion = best

persist proposed finalist
await explicit lock
verify_once(baseline, locked_finalist, HOLDOUT)
report paired observed outcomes
```

Defaults: two rounds, two candidates per round, stop if validation perfect or no improvement, stop on caps. Incomplete candidates are not ranked. If no candidate improves, baseline remains finalist.

### Selection policy

1. Candidate must complete the exact frozen validation set, have no unresolved infrastructure error and meet at least baseline schema-valid count.
2. Primary criterion: strictly passing validation cases. Require improvement of at least one case over champion.
3. Tie between improved candidates: more schema-valid outputs, then fewer characters, then stable ID. Keep champion for an exact incumbent tie.
4. Record eligible/rejected candidates, denominators, tie-break decision and policy version. Changing policy creates a new revision.
5. Optional manual eligible finalist override must be logged and disclosed. Recommended default is engine-selected champion.

## 6. Evaluators, metrics and experiment protocol

### Case lifecycle

1. Render immutable envelope + specific version + case input; hash request.
2. Call provider under frozen settings.
3. Persist response text, actual latency, token usage if available, finish reason and errors.
4. Strict JSON parser (no markdown fences/trailing text unless declared by contract).
5. Validate required fields, enum, types, extra properties and nullability.
6. Compare to deterministic reference and emit pass/fail and failure codes.
7. Persist unique case result; provider retries are separate audited attempts.

| Failure code | Meaning |
|---|---|
| invalid_json | Output violates JSON format |
| schema_violation | Missing, unexpected or invalid fields/types |
| wrong_label | Category not reference |
| field_mismatch | Extracted value incorrect |
| wrong_answer | Answer not in approved aliases |
| unsupported_evidence | Invalid or incorrect evidence set |
| wrong_abstention | Guessed when unanswerable or refused answerable context |
| provider_refusal | Provider refusal, separate task non-pass |
| provider_error | Network, rate limit, auth or system failure |
| canceled_or_budget | Incomplete, not a model response |

Never turn refusals into attempts to bypass safety. Tasks are harmless synthetic benchmarks.

### Metric definitions

| Metric | Calculation |
|---|---|
| Strict pass rate | Strictly passing / scheduled cases on complete comparable runs |
| Format validity | Schema-valid / received model responses, show denominator |
| Field matches | Correct extracted fields / all expected fields (secondary) |
| Robustness | Strict pass on pre-tagged challenge slice, show sample count |
| Completion rate | Scored / scheduled, plus separate provider errors and cancellation |
| Latency | Median, optionally p95 with sample size and documented quantile method, ms |
| Tokens | Provider-reported input/output usage only; missing = unknown, not zero |
| Cost estimate | Only if known rates supplied, with units/date; not an assumed free tier |
| Holdout improvement | Finalist pass rate minus baseline pass rate, percentage points |
| Paired results | Both pass, baseline only, finalist only, both fail |

Small six-case validation/holdout sets mean one case = 16.7 percentage points. Display counts and denominators; avoid claims of statistical significance. Partial evaluations may display progress but cannot be ranked or compared as final accuracy. Provider errors may receive bounded retry; unresolved errors make the result incomplete/incomparable rather than silently counting errors as model mistakes.

### Holdout rules

- Freeze baseline, finalist, dataset, task/evaluator versions, model and inference settings before holdout job. One final job per locked experiment revision; idempotent requests refer to same job.
- Compare both on identical holdout cases. If baseline = finalist, run one version and reuse rows, labeling no prompt change.
- Failed/canceled final job has no complete report; explicit resume of same locked revision can fill missing cases under budget and audit, never change prompt.
- Reveal details only in authorized final state. Further development after holdout exposure needs a new untouched holdout for a new generalization claim.
- Separate cross-model comparisons: same fixed prompt/data under different model conditions; never attribute a model change to prompt effects.
- Report actual measurements only. Synthetic, small samples are a methodological demonstration, not production reliability proof.

## 7. Provider and execution architecture

```python
class ModelProvider(Protocol):
    async def generate(self, request: GenerateRequest) -> GenerateResult: ...

# Request: purpose, system envelope, user payload, output schema,
# model, config, token cap, timeout, fingerprint
# Result: text, nullable usage, latency_ms, finish_reason,
# provider/model metadata, provider request ID if available
```

Implement Gemini adapter first; optional Ollama with configurable endpoint and model. Verify actual installed SDK and provider support rather than inventing model names. Keep mapping inside adapters. No provider keys in frontend/logs/database snapshots.

Fixture adapter returns explicitly defined deterministic synthetic outputs (e.g. one known baseline formatting failure, successful candidate) to exercise mechanics without internet. Every fixture screen, report and export must be labeled **FIXTURE / SIMULATED**. Never mix fixture results into live comparisons or market fixture improvement as research evidence.

One default task: baseline 18 train+validation calls; 4 candidates × 18 = 72; baseline/finalist holdout 12; plus up to 2 generation calls = **104 normal provider calls**. Counts fall with stops or identical finalists. Retries cost extra, so cap attempts (e.g. 120 total, reserve holdout allowance), concurrency 2, timeout 30 s, max wall time 30 min configurable. Three tasks are three experiments. Show estimate before start. Track attempts before network requests to survive worker restart. Apply bounded exponential backoff/jitter to transient timeout, 429 and 5xx; stop permanent auth/config failures. No infinite retries or silent paid-provider fallback. External calls may repeat after crash: deduplicate DB results, not claim exactly-once billing.

## 8. Database model

UUIDs except stable task/case keys; UTC timestamps. Foreign keys, enums, unique constraints and clean Alembic migrations.

| Table | Key fields |
|---|---|
| projects | id, name, task_id, created_at |
| task_versions | task_id, version, schemas, evaluator_version |
| datasets | id, task_id, version, manifest_hash, source |
| dataset_cases | id, dataset_id, case_key, split, input_json, reference_json, tags; unique dataset/case |
| prompt_versions | id, project_id, parent_id, instruction, normalized_hash, strategy, rationale; immutable |
| experiments | id, project_id, dataset_id, task_version, baseline_prompt_id, finalist_prompt_id nullable, state, config_json, config_hash, lock_at |
| evolution_rounds | id, experiment_id, ordinal, previous_champion_id, chosen_prompt_id, decision_json |
| experiment_candidates | experiment_id, round_id, prompt_version_id, status, rejected_reason |
| evaluations | id, experiment_id, prompt_version_id, split, provider, model, inference_config_hash, status; unique experiment/version/split/config |
| case_results | id, evaluation_id, dataset_case_id, response_text, parsed_json, score_json, failure_codes, status; unique evaluation/case |
| provider_attempts | id, experiment_id, evaluation_id nullable, case_id nullable, purpose, request_hash, attempt_number, usage_json nullable, latency_ms, status, error_code |
| jobs | id, experiment_id, kind, state, worker_id, lease_until, heartbeat_at, progress_json, cancel_requested, last_error |
| experiment_events | id, experiment_id, event_type, payload_json, created_at |

Never overwrite a prompt; edit creates immutable child. Experiment snapshot contains nonsecret model config, exact task/dataset/evaluator versions, selection policy, budget and generator version. Hash canonical serialization. Aggregates derive from case results (or transactionally invalidated caches).

```mermaid
erDiagram
    PROJECTS ||--o{ PROMPT_VERSIONS : owns
    PROJECTS ||--o{ EXPERIMENTS : runs
    DATASETS ||--o{ DATASET_CASES : includes
    DATASETS ||--o{ EXPERIMENTS : freezes
    EXPERIMENTS ||--o{ EVOLUTION_ROUNDS : contains
    EXPERIMENTS ||--o{ EVALUATIONS : produces
    EVALUATIONS ||--o{ CASE_RESULTS : measures
    DATASET_CASES ||--o{ CASE_RESULTS : referenced
    EXPERIMENTS ||--o{ JOBS : schedules
    EXPERIMENTS ||--o{ PROVIDER_ATTEMPTS : consumes
```

## 9. REST API and jobs

All endpoints under /api/v1. Error object: {error:{code,message,details?,request_id}}. Use 422 for schema, 404 missing resource, 409 state/revision conflict, 429 applicable limits. Sanitize provider errors.

| Method / endpoint | Purpose |
|---|---|
| GET /health | API/database readiness |
| GET /tasks | Task schemas, output contract |
| GET /datasets?task_id=... | Manifest and split counts, no sealed cases |
| GET /providers | Enabled nonsecret model configs/capabilities |
| POST /projects | Project + baseline |
| GET /projects/{id} | Project and history |
| POST /projects/{id}/prompts | Create immutable child |
| GET /projects/{id}/prompts | Version lineage |
| POST /experiments | Freeze config, enqueue evolution |
| GET /experiments/{id} | State, progress, budget and champion |
| GET /experiments/{id}/rounds | Candidates and decisions |
| GET /experiments/{id}/evaluations?split=... | Summaries, enforce holdout rules |
| GET /evaluations/{id}/cases | Paginated evidence with split controls |
| POST /experiments/{id}/cancel | Request cancellation |
| POST /experiments/{id}/lock | Finalist ID and optional override reason |
| POST /experiments/{id}/holdout | One idempotent verification job |
| GET /experiments/{id}/report | Complete paired report only |
| GET /experiments/{id}/export?format=json/csv | Sanitized permitted artifact |

```json
{
  "project_id":"uuid",
  "baseline_prompt_id":"uuid",
  "dataset_id":"uuid",
  "inference":{"provider":"gemini","model":"configured-model-id","temperature":0,"max_output_tokens":256},
  "generator":{"provider":"gemini","model":"configured-model-id"},
  "evolution":{"max_rounds":2,"candidates_per_round":2,"stop_on_stagnation":true},
  "budget":{"max_provider_attempts":120,"concurrency":2,"timeout_seconds":30,"max_wall_seconds":1800}
}
```

POST returns 202 with experiment_id/job_id/state. Validate project ownership (in multi-user extension), relationship of baseline/task/dataset, provider availability and caps. Use idempotency for creation, lock and final actions; duplicate key with conflicting payload rejected.

```text
queued -> evaluating_baseline -> evolving -> awaiting_lock -> locked
locked -> verifying_holdout -> completed
active -> canceling -> canceled
active -> failed
evolving -> awaiting_lock (stagnation / budget with complete champion)
```

Claim queued or expired jobs in short PostgreSQL row-lock transaction, heartbeat and lease token; release transaction before network calls. Each result commit verifies live lease and uniqueness. Resume existing committed cases after restart, never double-count them. Cancel stops scheduling and attempts to cancel in-flight work, preserves completed evidence. Persist progress after cases; poll 1–2 seconds with backoff. One worker by default with bounded provider concurrency. Incomplete holdout can resume same locked revision under explicit audited policy; never unlock or mutate it.

## 10. UX and interface

Distinct dark research-console style: graphite/ink background, warm off-white text, restrained ember-orange accent, clear typography and accessible contrast. No imitation of existing proprietary UI, decorative filler badges or invented KPIs.

1. **Projects:** name, task, last experiment, status, create.
2. **Task Lab:** schema, dataset manifest and counts, train sample, provider/model, editor, budget, start.
3. **Evolution Arena:** progress rail, candidates, prompt lineage, diff, proposed rationale, train-vs-validation counts, cancel.
4. **Evidence Inspector:** per-case input/expected/output when permitted, parser result, failure code, latency and attempts; search/filter.
5. **Final Report:** paired holdout counts, delta in percentage points, changed cases, latency/token summaries, tested prompt and export, limitations.
6. **Model compare:** optional; separate completed comparable runs only.

Design for empty, loading, active, incomplete, cancellation, unavailable provider, no-improvement, locked and failed states. LIVE or FIXTURE label on experiment/results and exports. Use responsive layout, keyboard-friendly controls and table alternative to charts. Every advertised control must be functional, not screenshot-only.

## 11. Safety and engineering integrity

- Treat all provider and dataset text as untrusted; validate/escape. Do not execute prompts or expose shell, credentials, DB or arbitrary tools.
- Limit text/body sizes, candidate counts, call budgets and concurrency; parameterized DB access.
- Secrets only server-side env, illustrative .env.example, Git ignore; never log credentials or headers.
- Allow only configured provider destinations, not arbitrary URL form inputs. Explain that live providers receive synthetic records. Fixture mode has no external model requests.
- Explicitly disclose refusals, errors, synthetic data, small dataset and model nondeterminism.
- Persist prompt hash, config hash, dataset/evaluator version, model ID, raw response, attempts and actual timestamps. Do not claim deterministic LLM output.

## 12. Tests and acceptance criteria

| Level | Tests |
|---|---|
| Unit | Strict parsing; task expected/incorrect/edge cases; evidence validation; dedup; ranking/ties; budget incl retries; incomplete metrics |
| API/DB | Empty DB migrations/seed; relationship validation; immutability; state conflicts; holdout invisibility; idempotent lock/final; lease/restart/cancel; secret-free output |
| Provider | Mocked success, timeout/429, permanent auth, malformed response, usage missing; deterministic fixture; optional live smoke |
| Browser | Actual API/DB backed creation → evaluation → evidence → lock → final → export; no-improvement and error/cancel views |
| Manual | One real harmless live experiment if provider available; export exact observed data |

Done when clean checkout starts from README; 72 reviewed cases are validated; completed scores trace to response/model/prompt/test; generator receives no validation/holdout case details; incomplete scores cannot rank; fixture labeled; deterministic tests run without paid provider; browser happy path uses backend.

## 13. Four-member work plan

| Owner | Work | Integration contract |
|---|---|---|
| Member 1 — Frontend | UI, editor, arena, diff, evidence, report, accessibility | Working typed API flow |
| Member 2 — AI | Providers, generator, orchestration, budgets | Tested provider adapter/mutation |
| Member 3 — Evaluation | Dataset, labels/splits, scoring, protocol and experimental results | 72 reviewed cases, evaluator tests |
| Member 4 — Backend | API, DB, migration, job worker, integration, Docker | Durable end-to-end lifecycle |

Phases: (1) foundation/schema/seed (2) one-task vertical baseline slice (3) evolution (4) remaining tasks + holdout/report (5) integration/security/browser tests (6) genuine demo/exports/viva. Merge small tested features. Update docs/HANDOFF.md with branch/commit, working commands, outcomes, next tasks and known issues.

## 14. Demo and viva

1. Explain why one-shot prompt rewriting is guesswork.
2. Show task contract, baseline and provider mode.
3. Run bounded evolution; examine train failure, candidate diff and rationale.
4. Show validation counts and the selection decision, including rejected versions.
5. Lock finalist; demonstrate holdout was not used in selection.
6. Compare final observed results (including no improvement if that occurs).
7. Export prompt/report and explain limits. If live run takes too long, use a timestamped genuine previously completed run, not invented data. Fixture fallback demonstrates mechanics only.

**Why deterministic scoring?** Chosen tasks have checkable references; no subjective LLM judge needed.\
**Is this reinforcement learning?** No. It is bounded iterative prompt search, with no weight updates.\
**Why three splits?** Train informs edits, validation selects, holdout independently verifies.\
**What if no improvement?** Keep baseline and report it.\
**What makes it autonomous?** Failure analysis, proposal, evaluation and selection run automatically within bounds; final test requires user lock.\
**Limitations?** Small synthetic datasets, possible provider nondeterminism, finite candidate space and no production generalization guarantee.

**Key deliverable:** an auditable experimental record, not a promise every rewritten prompt is better.
