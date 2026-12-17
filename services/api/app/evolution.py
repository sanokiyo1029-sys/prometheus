from typing import Literal

from pydantic import Field, ValidationError

from .tasks import Strict, digest, normalized, parse_json

POLICY = "validation-strict-v1"
GENERATOR = "train-feedback-v1"
Strategy = Literal[
    "clarify_boundaries",
    "enforce_format",
    "handle_missing",
    "clarify_ambiguity",
    "add_train_example",
    "simplify",
]
Failure = Literal[
    "invalid_json",
    "schema_violation",
    "wrong_label",
    "field_mismatch",
    "wrong_answer",
    "unsupported_evidence",
    "wrong_abstention",
    "provider_refusal",
]


class Draft(Strict):
    instruction: str = Field(min_length=1, max_length=4000)
    strategy: Strategy
    rationale: str = Field(min_length=1, max_length=600)
    targeted_failure_codes: list[Failure] = Field(max_length=8)


CANDIDATE_SCHEMA = {
    "type": "object",
    "properties": {"candidates": {"type": "array", "items": Draft.model_json_schema()}},
    "required": ["candidates"],
    "additionalProperties": False,
}


def proposals(text, limit, seen):
    try:
        parsed = parse_json(text)
    except (ValueError, TypeError, RecursionError):
        return [(None, "invalid_generator_json")]
    if (
        not isinstance(parsed, dict)
        or set(parsed) != {"candidates"}
        or not isinstance(parsed["candidates"], list)
    ):
        return [(None, "invalid_generator_shape")]
    candidates = parsed["candidates"]
    if not 1 <= len(candidates) <= limit:
        return [(None, "invalid_candidate_count")]
    results = []
    for row in candidates:
        try:
            draft = Draft.model_validate(row)
        except ValidationError:
            results.append((None, "invalid_candidate"))
            continue
        fingerprint = digest(normalized(draft.instruction))
        if not draft.instruction.strip() or not draft.rationale.strip():
            results.append((None, "blank_candidate"))
        elif fingerprint in seen:
            results.append((None, "duplicate_instruction"))
        else:
            results.append((draft, None))
            seen.add(fingerprint)
    return results


def choose_candidate(candidates, baseline_schema, champion_score):
    eligible = []
    decisions = {}
    for prompt, metrics in candidates:
        if not metrics["complete"]:
            decisions[prompt.id] = "incomplete"
        elif metrics["schema_valid"] < baseline_schema:
            decisions[prompt.id] = "below_baseline_schema_count"
        elif metrics["passed"] <= champion_score:
            decisions[prompt.id] = "no_strict_improvement"
        else:
            eligible.append((prompt, metrics))
            decisions[prompt.id] = "eligible"
    eligible.sort(
        key=lambda item: (-item[1]["passed"], -item[1]["schema_valid"], len(item[0].instruction), item[0].id)
    )
    best = eligible[0][0] if eligible else None
    if best:
        decisions[best.id] = "selected"
    return best, decisions
