# Faculty demo

1. **0:00–0:40.** Create a ticket classification project. Show its contract, training example, data split, and baseline. Select fixture-standard and explain the **FIXTURE / SIMULATED** badge.
2. **0:40–1:30.** Start an experiment. Show the provider attempt cap, baseline evidence and rejected or outscored edits. Select a candidate in the arena to inspect its exact changes and proposed rationale.
3. **1:30–2:20.** Open Evidence Inspector. Find a formatting failure and inspect its input, raw response, evaluator decision and provider attempt. Return to the arena and show the validation score and selected version.
4. **2:20–3:30.** In Final Report, confirm and lock the finalist, run holdout, then read the paired counts and percentage-point change. Download JSON or CSV. Mention that the six holdout cases and draft synthetic labels limit the evidence.

If using a live model, use an approved configured account and describe observed results. A timestamped genuine report can support a live demo when provider calls take too long. The fixture illustrates the application mechanics.

- **Why deterministic scoring?** Each benchmark has checkable reference labels, allowed answer aliases, or approved evidence sets.
- **Why three splits?** Train informs changes, validation ranks candidates, and the locked holdout estimates performance on unseen cases.
- **What if nothing improves?** The baseline remains the finalist. The no-improvement fixture demonstrates this; the system runs one holdout evaluation and reuses it for both versions.
- **Does it fine-tune a model?** The engine edits prompts through bounded search. Model weights stay untouched.
- **Can a live run be reproduced bit for bit?** Frozen settings and provenance let you re-run the same experiment. Provider outputs can vary.
