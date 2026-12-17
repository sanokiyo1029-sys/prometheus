import asyncio
import os
from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import main as api_main
from app import worker
from app.db import Attempt, DatasetCase, Evaluation, Experiment, Job, Session, new_id, now
from app.main import app
from app.seed import seed

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_POSTGRES_TESTS") != "1", reason="requires a migrated disposable database"
)


@pytest.fixture(scope="module")
def client():
    seed()
    return TestClient(app)


def request(client, method, path, status=200, **kwargs):
    response = client.request(method, "/api/v1" + path, **kwargs)
    assert response.status_code == status, response.text
    return response.json() if "json" in response.headers.get("content-type", "") else response.text


def experiment(client, task="ticket_classification", model="fixture-standard", attempts=120):
    project = request(client, "POST", "/projects", 201, json={"name": "Integration fixture", "task_id": task})
    dataset = request(client, "GET", "/datasets", params={"task_id": task})[0]
    body = {
        "project_id": project["id"],
        "baseline_prompt_id": project["baseline"]["id"],
        "dataset_id": dataset["id"],
        "inference": {"model": model},
        "budget": {"max_provider_attempts": attempts},
    }
    key = {"Idempotency-Key": str(uuid4())}
    started = request(client, "POST", "/experiments", 202, json=body, headers=key)
    assert started == request(client, "POST", "/experiments", 202, json=body, headers=key)
    conflict = request(client, "POST", "/experiments", 409, json={**body, "confirm_live": True}, headers=key)
    assert conflict["error"]["code"] == "idempotency_conflict"
    return project, started


def run_job(job_id):
    job = worker.claim(new_id())
    assert job and job.id == job_id
    asyncio.run(worker.run_job(job))


@pytest.mark.parametrize("task", ["ticket_classification", "order_extraction", "grounded_qa"])
def test_full_workflow(client, task, monkeypatch):
    project, started = experiment(client, task)
    exp = "/experiments/" + started["experiment_id"]
    seen = []
    original = worker.generate

    async def inspect(provider, request):
        if request.purpose == "candidate_generation":
            seen.extend(entry["case"] for entry in request.payload["train_failures"])
            assert all(int(key[-3:]) <= 12 for key in seen)
        return await original(provider, request)

    monkeypatch.setattr(worker, "generate", inspect)
    request(client, "GET", exp + "/evaluations?split=holdout", 404)
    request(client, "POST", exp + "/holdout", 409)
    run_job(started["job_id"])
    assert seen
    result = request(client, "GET", exp)
    assert result["state"] == "awaiting_lock"
    assert result["stop_reason"] == "perfect_validation" and result["attempt_count"] == 55
    assert result["finalist_id"] != result["baseline_id"]
    assert "GEMINI_API_KEY" not in str(result)
    evaluations = request(client, "GET", exp + "/evaluations")
    assert {row["split"] for row in evaluations} == {"train", "validation"}
    items = request(client, "GET", "/evaluations/" + evaluations[0]["id"] + "/cases", params={"limit": 1})
    assert len(items["items"]) == 1 and items["mode"] == "FIXTURE / SIMULATED"

    with Session.begin() as db:
        frozen = db.get(Experiment, started["experiment_id"])
        hidden = Evaluation(
            experiment_id=frozen.id,
            prompt_id=frozen.baseline_id,
            split="holdout",
            provider="fixture",
            model=frozen.config["inference"]["model"],
            config_hash=frozen.config_hash,
            scheduled=6,
        )
        db.add(hidden)
        db.flush()
        hidden_id = hidden.id
    request(client, "GET", "/evaluations/" + hidden_id + "/cases", 404)

    locked = request(client, "POST", exp + "/lock")
    assert locked["locked_at"] == request(client, "POST", exp + "/lock")["locked_at"]
    holdout = request(client, "POST", exp + "/holdout", 202, json={})
    assert holdout["job_id"] == request(client, "POST", exp + "/holdout", 202)["job_id"]
    request(client, "GET", exp + "/report", 409)
    request(client, "GET", exp + "/export", 409)
    request(client, "GET", "/evaluations/" + hidden_id + "/cases", 404)
    run_job(holdout["job_id"])
    final = request(client, "GET", exp + "/report")
    assert final["mode"] == "FIXTURE / SIMULATED"
    assert final["baseline"]["metrics"]["passed"] == 3 and final["finalist"]["metrics"]["passed"] == 6
    assert final["baseline"]["config_hash"] == final["finalist"]["config_hash"]
    assert final["paired"]["finalist_only"] == 3
    assert final["delta_percentage_points"] == 50
    paired_cases = final["paired_cases"]
    assert len(paired_cases) == 6 and len({row["case_key"] for row in paired_cases}) == 6
    assert all(row["finalist_passed"] for row in paired_cases)
    assert sum(row["baseline_passed"] for row in paired_cases) == 3
    assert "FIXTURE / SIMULATED" in request(client, "GET", exp + "/export?format=csv")
    exported = request(client, "GET", exp + "/export")
    assert exported["tested_prompt"]["id"] == result["finalist_id"]
    assert exported["paired_cases"] == paired_cases
    before = project["baseline"]
    edited = request(
        client,
        "POST",
        "/projects/" + project["id"] + "/prompts",
        201,
        json={"parent_id": before["id"], "instruction": before["instruction"] + " Keep the task concise."},
    )
    assert edited["parent_id"] == before["id"]
    prompts = request(client, "GET", "/projects/" + project["id"] + "/prompts")
    assert next(p for p in prompts if p["id"] == before["id"])["instruction"] == before["instruction"]


def test_no_improvement_and_single_holdout(client):
    _, started = experiment(client, model="fixture-no-improvement")
    exp = "/experiments/" + started["experiment_id"]
    run_job(started["job_id"])
    request(client, "POST", exp + "/lock")
    verify = request(client, "POST", exp + "/holdout", 202)
    run_job(verify["job_id"])
    final = request(client, "GET", exp + "/report")
    assert final["same_prompt"]
    assert final["delta_percentage_points"] == 0
    assert final["experiment"]["attempt_count"] == 61


def test_budget_retains_best_complete_candidate(client):
    _, started = experiment(client, attempts=49)
    exp = "/experiments/" + started["experiment_id"]
    run_job(started["job_id"])
    state = request(client, "GET", exp)
    assert state["attempt_count"] == 37 and state["stop_reason"] == "attempt_budget"
    candidates = request(client, "GET", exp + "/rounds")[0]["candidates"]
    assert state["finalist_id"] == candidates[0]["prompt_id"]
    assert candidates[1]["reason"] == "incomplete"


def test_canceled_holdout_resumes_same_locked_job(client, monkeypatch):
    _, started = experiment(client)
    exp = "/experiments/" + started["experiment_id"]
    run_job(started["job_id"])
    locked = request(client, "POST", exp + "/lock")
    holdout = request(client, "POST", exp + "/holdout", 202)
    original = api_main.job_and_experiment
    queries = []

    def stale_once(db, experiment_id, kind=None):
        queries.append(kind)
        if len(queries) == 1:
            return original(db, experiment_id, "evolution")
        return original(db, experiment_id, kind)

    monkeypatch.setattr(api_main, "job_and_experiment", stale_once)
    assert request(client, "POST", exp + "/cancel")["state"] == "canceled"
    assert len(queries) == 2
    request(client, "GET", exp + "/evaluations?split=holdout", 404)
    resumed = request(client, "POST", exp + "/holdout", 202, json={"resume": True})
    assert resumed["job_id"] == holdout["job_id"]
    run_job(resumed["job_id"])
    done = request(client, "GET", exp + "/report")["experiment"]
    assert done["locked_at"] == locked["locked_at"] and done["finalist_id"] == locked["finalist_id"]


def test_error_retry_and_incomplete_scores(client):
    _, started = experiment(client, model="fixture-provider-error")
    exp = "/experiments/" + started["experiment_id"]
    run_job(started["job_id"])
    state = request(client, "GET", exp)
    assert state["last_error"] == "baseline_incomplete"
    assert state["attempt_count"] == 19
    train = request(client, "GET", exp + "/evaluations?split=train")[0]
    assert train["metrics"]["strict_rate"] is None
    assert train["metrics"]["provider_errors"] == 1
    request(client, "POST", exp + "/lock", 409)


def test_lease_recovery_persists_attempt_cap_and_cancellation(client):
    _, started = experiment(client, attempts=31)
    exp = "/experiments/" + started["experiment_id"]
    claimed = worker.claim(new_id())
    assert claimed.id == started["job_id"]
    with Session.begin() as db:
        job = db.get(Job, claimed.id)
        job.lease_until = now() - timedelta(seconds=1)
        db.add(
            Attempt(
                experiment_id=claimed.experiment_id,
                purpose="evaluation",
                request_hash="0" * 64,
                ordinal=1,
                status="started",
            )
        )
    resumed = worker.claim(new_id())
    assert resumed.lease_token != claimed.lease_token
    with pytest.raises(worker.LeaseExpired):
        worker.Run(claimed)
    asyncio.run(worker.run_job(resumed))
    state = request(client, "GET", exp)
    assert state["attempt_count"] == 19
    assert state["stop_reason"] == "attempt_budget"
    with Session() as db:
        prior = db.scalar(
            select(Attempt).where(Attempt.experiment_id == claimed.experiment_id, Attempt.ordinal == 1)
        )
        assert prior.status == "interrupted"

    _, next_start = experiment(client)
    path = "/experiments/" + next_start["experiment_id"]
    assert request(client, "POST", path + "/cancel")["state"] == "canceled"
    assert request(client, "POST", path + "/cancel")["state"] == "canceled"
    assert worker.claim(new_id()) is None


def test_relations_and_validation(client):
    project, started = experiment(client, task="grounded_qa")
    available = request(client, "GET", "/datasets?task_id=ticket_classification")[0]
    response = request(
        client,
        "POST",
        "/experiments",
        409,
        json={
            "project_id": project["id"],
            "baseline_prompt_id": project["baseline"]["id"],
            "dataset_id": available["id"],
        },
    )
    assert response["error"]["code"] == "incompatible_inputs"
    assert available["train_example"]["case_key"] == "tc-001"
    with Session() as db:
        assert db.scalar(select(DatasetCase).where(DatasetCase.split == "holdout").limit(1))
    request(client, "POST", f"/experiments/{started['experiment_id']}/cancel")
    invalid = request(
        client, "POST", "/projects", 422, json={"name": "private-example-value", "task_id": "bad"}
    )
    assert "private-example-value" not in str(invalid)
