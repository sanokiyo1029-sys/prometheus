# Evaluation protocol

Each registered task has a fixed input schema, output schema, evaluator version, and dataset version. The v1.0 datasets contain 24 distinct fictional cases per task. Source JSON is sealed by a SHA-256 hash over canonical dataset JSON. The ordinary API shows split counts and one train example. The local source files and database retain every case.

| Task | Strict pass |
| --- | --- |
| Ticket classification | Plain JSON with exactly one required enum field matching the reference. |
| Order extraction | All three fields are required. Null denotes absence. Quantity must be an integer between 1 and 999. IDs have one letter and three digits and compare in uppercase. Issue is one of damaged, missing, wrong_item, delayed, or null. |
| Grounded Q&A | A case-insensitive, whitespace-normalized answer alias and an exact, duplicate-free approved evidence set. Unanswerable cases use the case-sensitive INSUFFICIENT_INFORMATION value and empty evidence. |

The parser rejects fenced JSON, extra prose, duplicate JSON keys, nonfinite values, extra schema fields, and invalid or coerced types. The fixed envelope tells the model to treat case input as data. Gemini receives the editable instruction as separate system content and the serialized case as user content.

Train failures provide case-level generator feedback. Validation ranks eligible candidates by strict passes, schema-valid count, shorter instruction, then stable ID. A candidate requires a complete evaluation, baseline-level validation schema validity, and at least one additional strict validation pass. Stop at perfect validation, stagnation by default, the configured round limit, or resources. A case that returns a provider refusal is a recorded non-pass. An unresolved provider error makes the evaluation incomplete. Reports derive metrics from persisted output and attempts.

The operator locks the selected finalist before the holdout job exists. Baseline and finalist have the same frozen benchmark, inference settings, provider, and model. When they share a prompt ID, the system runs and reuses one holdout evaluation. A completed report shows paired outcomes and delta in percentage points. Six cases give 16.7 percentage points per case. P50 latency is the median of successful/refused attempts for the evaluation. Token sums reflect provider-reported calls only, and an absent sum is unknown. The challenge denominator counts received responses tagged as challenge. Fixture results use simulated responses and measured local execution timing.

The 120-attempt default includes candidate generation and retries and reserves 12 calls from evolution for holdout. Each job has a wall-time limit. An explicit resume grants a new time window but retains the original attempt cap and locked revision. Short-lived PostgreSQL row locks protect job claims and lease writes. A recovery can repeat a provider call if the old attempt was sent before a crash. Its attempt still counts. Completed case rows are reused. Progress tracks committed case rows and excludes unpersisted calls.

## Team review status

All 72 examples and their labels are draft. Generated reference agreement and validator success establish mechanical consistency only. Two team members should independently label cases without looking at the provided labels, reconcile disagreements, check for ambiguous items and split leakage, then record their decisions against the dataset version. Any content or label revision requires a new version and manifest. Choose a fresh untouched holdout for a new generalization claim after the existing holdout is revealed.
