import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from app.evolution import choose_candidate, proposals
from app.providers import Gemini, Request, generate
from app.seed import dataset_files
from app.tasks import TASKS, digest, score

ROOT = Path(__file__).resolve().parents[3] / "datasets"


@pytest.mark.parametrize(
    "text,code",
    [
        ('```json\n{"category":"other"}\n```', "invalid_json"),
        ('{"category":"other"} extra', "invalid_json"),
        ('{"category":"other","category":"other"}', "invalid_json"),
        ('{"category":NaN}', "invalid_json"),
        ('{"category":"other","extra":0}', "schema_violation"),
        ('{"category":4}', "schema_violation"),
        ('{"category":"technical"}', "wrong_label"),
    ],
)
def test_strict_classification(text, code):
    assert score("ticket_classification", text, {"category": "other"})[2] == [code]


def test_scoring_edges():
    assert score("ticket_classification", '{"category":"other"}', {"category": "other"})[1]["passed"]
    extraction = {"order_id": "A101", "quantity": None, "issue_type": "damaged"}
    assert score(
        "order_extraction", '{"order_id":"a101","quantity":null,"issue_type":"damaged"}', extraction
    )[1]["passed"]
    assert score(
        "order_extraction", '{"order_id":"a101","quantity":true,"issue_type":"damaged"}', extraction
    )[2] == ["schema_violation"]
    assert score("order_extraction", '{"order_id":"a101","quantity":2,"issue_type":"damaged"}', extraction)[
        2
    ] == ["field_mismatch"]
    assert score(
        "grounded_qa",
        '{"answer":"  BLUE  HALL ","evidence_ids":["B","A"]}',
        {"aliases": ["Blue Hall"], "evidence_sets": [["A", "B"]]},
    )[1]["passed"]
    assert score(
        "grounded_qa",
        '{"answer":"blue hall","evidence_ids":["B","B"]}',
        {"aliases": ["Blue Hall"], "evidence_sets": [["B"]]},
    )[2] == ["unsupported_evidence"]
    assert score(
        "grounded_qa",
        '{"answer":"another hall","evidence_ids":["B"]}',
        {"aliases": ["Blue Hall"], "evidence_sets": [["B"]]},
    )[2] == ["wrong_answer"]
    assert score(
        "grounded_qa",
        '{"answer":"Guess","evidence_ids":[]}',
        {"aliases": ["INSUFFICIENT_INFORMATION"], "evidence_sets": [[]]},
    )[2] == ["wrong_abstention"]
    assert score(
        "grounded_qa",
        '{"answer":"INSUFFICIENT_INFORMATION","evidence_ids":[]}',
        {"aliases": ["INSUFFICIENT_INFORMATION"], "evidence_sets": [[]]},
    )[1]["passed"]


@pytest.mark.parametrize("task", TASKS)
def test_manifests(task):
    entries, manifest = dataset_files(task, ROOT)
    assert len(entries) == 24
    assert digest(entries) == manifest["sha256"]


@pytest.mark.parametrize("corrupt", ["missing", "duplicate", "split", "reference", "checksum"])
def test_bad_manifest_or_cases(tmp_path, corrupt):
    task = "ticket_classification"
    entries, manifest = dataset_files(task, ROOT)
    if corrupt == "missing":
        entries.pop()
    elif corrupt == "duplicate":
        entries[1]["case_key"] = entries[0]["case_key"]
    elif corrupt == "split":
        entries[0]["split"] = "validation"
    elif corrupt == "reference":
        entries[0]["reference"]["category"] = "unknown"
    if corrupt != "checksum":
        manifest["sha256"] = digest(entries)
    else:
        manifest["sha256"] = "0" * 64
    for folder, content in (("source", entries), ("manifests", manifest)):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / f"{task}.json").write_text(json.dumps(content))
    with pytest.raises(ValueError):
        dataset_files(task, tmp_path)


def test_proposals_and_rank():
    candidate = {
        "instruction": " Better  rule ",
        "strategy": "simplify",
        "rationale": "Simpler",
        "targeted_failure_codes": [],
    }
    payload = json.dumps({"candidates": [candidate, candidate]})
    output = proposals(payload, 2, set())
    assert output[0][0].instruction.strip() == "Better  rule"
    assert output[1][1] == "duplicate_instruction"
    assert proposals(payload, 1, set()) == [(None, "invalid_candidate_count")]
    assert proposals("not JSON", 2, set()) == [(None, "invalid_generator_json")]
    for invalid in ({"strategy": "unknown"}, {"instruction": "a" * 4001}, {"rationale": " "}):
        assert proposals(json.dumps({"candidates": [{**candidate, **invalid}]}), 2, set())[0][0] is None
    rows = [
        ("incomplete", "A", 6, 6, False),
        ("low-format", "B", 6, 3, True),
        ("no-gain", "C", 2, 6, True),
        ("long", "Long prompt", 5, 5, True),
        ("b", "Good", 5, 5, True),
        ("a", "Same", 5, 5, True),
        ("schema", "A", 5, 4, True),
    ]
    ranking = [
        (
            SimpleNamespace(id=id_, instruction=text),
            {"passed": passes, "schema_valid": schema, "complete": complete},
        )
        for id_, text, passes, schema, complete in rows
    ]
    best, decisions = choose_candidate(ranking, 4, 2)
    assert best.id == "a"
    assert decisions["incomplete"] == "incomplete"
    assert decisions["low-format"] == "below_baseline_schema_count"
    assert decisions["no-gain"] == "no_strict_improvement"
    assert choose_candidate(ranking, 4, 6)[0] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["success", "missing_usage", "refusal", "bad_json", "429", "403", "timeout"])
async def test_gemini_adapter(kind):
    def fake(req):
        body = json.loads(req.content)
        assert req.headers["x-goog-api-key"] == "private-test-key"
        assert body["generationConfig"]["responseJsonSchema"] == {"type": "object"}
        assert "secret" not in str(req.url)
        if kind == "timeout":
            raise httpx.ReadTimeout("timed out")
        if kind in ("429", "403"):
            return httpx.Response(int(kind))
        if kind == "bad_json":
            return httpx.Response(200, content=b"malformed")
        if kind == "refusal":
            return httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}})
        data = {"candidates": [{"content": {"parts": [{"text": "{}"}]}, "finishReason": "STOP"}]}
        if kind == "success":
            data["usageMetadata"] = {"promptTokenCount": 14, "candidatesTokenCount": 2}
        return httpx.Response(200, json=data)

    provider = Gemini("private-test-key", httpx.MockTransport(fake))
    request = Request(
        "evaluation",
        "Envelope",
        {"case_input": {"message": "sample"}},
        {"type": "object"},
        "gemini-configured",
        0,
        128,
        2,
    )
    result, error, latency = await generate(provider, request)
    assert latency >= 0
    if kind in ("success", "missing_usage"):
        assert result.text == "{}"
        assert result.usage == ({"input": 14, "output": 2} if kind == "success" else None)
    elif kind == "refusal":
        assert result.refused
    else:
        assert (
            error.code
            == {
                "429": "rate_limit",
                "403": "auth",
                "timeout": "timeout",
                "bad_json": "malformed_provider_response",
            }[kind]
        )
