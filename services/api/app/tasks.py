import hashlib
import json
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Message(Strict):
    message: str = Field(min_length=1, max_length=2000)


class Classification(Strict):
    category: Literal["billing", "technical", "account", "other"]


class Extraction(Strict):
    order_id: str | None = Field(pattern=r"^[A-Za-z][0-9]{3}$")
    quantity: int | None = Field(ge=1, le=999)
    issue_type: Literal["damaged", "missing", "wrong_item", "delayed"] | None


class Passage(Strict):
    id: str = Field(pattern=r"^[A-Z][0-9]?$")
    text: str = Field(min_length=1, max_length=600)


class Question(Strict):
    passages: list[Passage] = Field(min_length=1, max_length=8)
    question: str = Field(min_length=1, max_length=500)


class Answer(Strict):
    answer: str = Field(min_length=1, max_length=200)
    evidence_ids: list[str] = Field(max_length=8)


class AnswerReference(Strict):
    aliases: list[str] = Field(min_length=1)
    evidence_sets: list[list[str]] = Field(min_length=1)


@dataclass(frozen=True)
class Task:
    title: str
    description: str
    instruction: str
    input: type[Strict]
    output: type[Strict]

    def public(self, task_id: str):
        return {
            "id": task_id,
            "version": "1.0",
            "evaluator_version": "1.0",
            "title": self.title,
            "description": self.description,
            "baseline": self.instruction,
            "input_schema": self.input.model_json_schema(),
            "output_schema": self.output.model_json_schema(),
        }


TASKS = {
    "ticket_classification": Task(
        "Ticket classification",
        "Route a support ticket to one of four categories.",
        "Classify the support message as billing, technical, account, or other. Return its category as JSON.",
        Message,
        Classification,
    ),
    "order_extraction": Task(
        "Order extraction",
        "Extract an order ID, quantity, and issue type from a message.",
        "Extract order_id, quantity, and issue_type from the message. Use null for absent fields.",
        Message,
        Extraction,
    ),
    "grounded_qa": Task(
        "Grounded Q&A",
        "Answer from supplied passages and cite the supporting passage IDs.",
        "Answer the question using only the passages. Return answer and evidence_ids. If the evidence is "
        "insufficient, return INSUFFICIENT_INFORMATION with an empty evidence list.",
        Question,
        Answer,
    ),
}
SENTINEL = "INSUFFICIENT_INFORMATION"
SPLITS = {"train": 12, "validation": 6, "holdout": 6}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def normalized(text):
    return " ".join(text.casefold().split())


def parse_json(text):
    def unique_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate JSON field")
            result[key] = value
        return result

    def reject_constant(value):
        raise ValueError(f"non-JSON constant: {value}")

    return json.loads(text, object_pairs_hook=unique_pairs, parse_constant=reject_constant)


def score(task_id, text, reference, refused=False):
    if refused:
        return None, {"passed": False, "schema_valid": False}, ["provider_refusal"]
    try:
        output = parse_json(text)
    except (ValueError, RecursionError):
        return None, {"passed": False, "schema_valid": False}, ["invalid_json"]
    try:
        TASKS[task_id].output.model_validate(output)
    except ValidationError:
        return None, {"passed": False, "schema_valid": False}, ["schema_violation"]

    failures = []
    details = {"schema_valid": True}
    if task_id == "ticket_classification":
        if output != reference:
            failures.append("wrong_label")
    elif task_id == "order_extraction":
        actual = dict(output)
        if actual["order_id"] is not None:
            actual["order_id"] = actual["order_id"].upper()
        matches = {key: actual[key] == value for key, value in reference.items()}
        details["field_matches"] = matches
        if not all(matches.values()):
            failures.append("field_mismatch")
    else:
        answer, evidence = output["answer"], output["evidence_ids"]
        aliases = reference["aliases"]
        if (answer == SENTINEL) != (aliases == [SENTINEL]):
            failures.append("wrong_abstention")
        elif answer != SENTINEL and normalized(answer) not in {normalized(alias) for alias in aliases}:
            failures.append("wrong_answer")
        if len(set(evidence)) != len(evidence) or set(evidence) not in [
            set(ids) for ids in reference["evidence_sets"]
        ]:
            failures.append("unsupported_evidence")
    details["passed"] = not failures
    return output, details, failures


def validate_case(task_id, case):
    task = TASKS[task_id]
    task.input.model_validate(case["input"])
    reference = case["reference"]
    if task_id != "grounded_qa":
        task.output.model_validate(reference)
        if not score(task_id, canonical(reference), reference)[1]["passed"]:
            raise ValueError("reference is not canonical")
        return
    ref = AnswerReference.model_validate(reference)
    ids = [p["id"] for p in case["input"]["passages"]]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate passage ID")
    if any(set(items) - set(ids) or len(items) != len(set(items)) for items in ref.evidence_sets):
        raise ValueError("invalid reference evidence")
    if any(not alias.strip() for alias in ref.aliases):
        raise ValueError("blank alias")
    if any(normalized(alias) == normalized(SENTINEL) for alias in ref.aliases):
        if ref.aliases != [SENTINEL] or ref.evidence_sets != [[]]:
            raise ValueError("invalid abstention")
    elif any(not items for items in ref.evidence_sets):
        raise ValueError("missing evidence")
    for alias in ref.aliases:
        for evidence in ref.evidence_sets:
            if not score(task_id, canonical({"answer": alias, "evidence_ids": evidence}), reference)[1][
                "passed"
            ]:
                raise ValueError("invalid QA reference")
