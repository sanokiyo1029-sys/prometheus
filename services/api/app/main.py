import csv
import io
import os
from typing import Annotated, Literal
from uuid import UUID

from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from .db import (
    Attempt,
    Candidate,
    CaseResult,
    Dataset,
    DatasetCase,
    Evaluation,
    Event,
    Experiment,
    Job,
    Project,
    Prompt,
    Round,
    Session,
    TaskVersion,
    new_id,
    now,
)
from .evolution import GENERATOR, POLICY
from .metrics import summarize
from .providers import provider_options
from .tasks import SPLITS, TASKS, digest, normalized

app = FastAPI(title="PROMETHEUS", version="1.0", docs_url="/docs")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[os.getenv("WEB_ORIGIN", "http://localhost:3000"), "http://127.0.0.1:3000"],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Idempotency-Key"],
)
V1 = "/api/v1"
ACTIVE = {"queued", "evaluating_baseline", "evolving", "verifying_holdout", "canceling"}


@app.middleware("http")
async def request_info(request, call_next):
    request.state.request_id = new_id()
    if request.method == "POST":
        raw_size = request.headers.get("content-length")
        if raw_size and (not raw_size.isdecimal() or int(raw_size) > 35_000):
            return error_response(request, 413, "payload_too_large", "The request body exceeds 35 KB.")
        size = 0
        chunks = []
        async for chunk in request.stream():
            size += len(chunk)
            if size > 35_000:
                return error_response(request, 413, "payload_too_large", "The request body exceeds 35 KB.")
            chunks.append(chunk)
        request._body = b"".join(chunks)
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    response.headers["Cache-Control"] = "no-store"
    return response


def error_response(request, status, code, message, details=None):
    payload = {"code": code, "message": message, "request_id": request.state.request_id}
    if details:
        payload["details"] = details
    return JSONResponse(
        {"error": payload}, status_code=status, headers={"X-Request-ID": request.state.request_id}
    )


@app.exception_handler(HTTPException)
def http_error(request, exc):
    return error_response(request, exc.status_code, exc.detail["code"], exc.detail["message"])


@app.exception_handler(RequestValidationError)
def validation_error(request, exc):
    details = [{"location": item["loc"], "code": item["type"]} for item in exc.errors()]
    return error_response(request, 422, "invalid_input", "Check the submitted fields.", details)


@app.exception_handler(SQLAlchemyError)
def storage_error(request, exc):
    return error_response(request, 503, "storage_unavailable", "The experiment database is unavailable.")


def fail(status, code, message):
    raise HTTPException(status, detail={"code": code, "message": message})


def required(db, model, identifier, *, lock=False):
    if lock:
        row = db.scalar(select(model).where(model.id == str(identifier)).with_for_update())
    else:
        row = db.get(model, str(identifier))
    if row is None:
        fail(404, "not_found", "The requested resource was not found.")
    return row


def fields(record, names):
    return {name: getattr(record, name) for name in names.split()}


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


Instruction = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
TaskID = Literal["ticket_classification", "order_extraction", "grounded_qa"]
Split = Literal["train", "validation", "holdout"]


class CreateProject(Input):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    task_id: TaskID
    instruction: Instruction | None = None


class CreatePrompt(Input):
    parent_id: UUID
    instruction: Instruction


class Inference(Input):
    provider: Literal["fixture", "gemini"] = "fixture"
    model: str = Field(default="fixture-standard", min_length=1, max_length=100)
    temperature: float = Field(default=0, ge=0, le=1)
    max_output_tokens: int = Field(default=256, ge=64, le=2048)


class Evolution(Input):
    max_rounds: int = Field(default=2, ge=1, le=3)
    candidates_per_round: int = Field(default=2, ge=1, le=3)
    stop_on_stagnation: bool = True


class Budget(Input):
    max_provider_attempts: int = Field(default=120, ge=31, le=200)
    concurrency: int = Field(default=2, ge=1, le=2)
    timeout_seconds: int = Field(default=30, ge=1, le=60)
    max_wall_seconds: int = Field(default=1800, ge=10, le=3600)


class Start(Input):
    project_id: UUID
    baseline_prompt_id: UUID
    dataset_id: UUID
    inference: Inference = Field(default_factory=Inference)
    evolution: Evolution = Field(default_factory=Evolution)
    budget: Budget = Field(default_factory=Budget)
    confirm_live: bool = False


def message(db, exp, name, **detail):
    db.add(Event(experiment_id=exp.id, event_type=name, payload=detail))


def prompt_data(prompt):
    return fields(prompt, "id project_id parent_id instruction normalized_hash strategy rationale created_at")


def dataset_data(db, dataset, eligible_sample=False):
    task_version = db.get(TaskVersion, dataset.task_version_id)
    data = {
        **fields(dataset, "id version manifest_hash source"),
        "task_id": task_version.task_id,
        "splits": SPLITS,
    }
    if eligible_sample:
        sample = db.scalar(
            select(DatasetCase)
            .where(DatasetCase.dataset_id == dataset.id, DatasetCase.split == "train")
            .order_by(DatasetCase.case_key)
            .limit(1)
        )
        data["train_example"] = {
            "case_key": sample.case_key,
            "input": sample.input_json,
            "reference": sample.reference,
        }
    return data


def state_data(db, exp):
    jobs = db.scalars(select(Job).where(Job.experiment_id == exp.id).order_by(Job.created_at)).all()
    attempt_count = db.scalar(
        select(func.count()).select_from(Attempt).where(Attempt.experiment_id == exp.id)
    )
    return {
        **fields(
            exp,
            "id project_id baseline_id finalist_id state config config_hash locked_at stop_reason "
            "last_error created_at",
        ),
        "attempt_count": attempt_count,
        "mode": exp.config["mode"],
        "jobs": [fields(job, "id kind status progress last_error") for job in jobs],
    }


def evaluation_data(db, evaluation):
    return {
        **fields(evaluation, "id prompt_id split provider model config_hash"),
        "metrics": summarize(db, evaluation),
        "mode": "FIXTURE / SIMULATED" if evaluation.provider == "fixture" else "LIVE",
    }


@app.get(V1 + "/health")
def health():
    with Session() as db:
        db.execute(text("SELECT 1"))
    return {"status": "ready"}


@app.get(V1 + "/tasks")
def tasks():
    return [task.public(task_id) for task_id, task in TASKS.items()]


@app.get(V1 + "/providers")
def providers():
    return provider_options()


@app.get(V1 + "/datasets")
def datasets(task_id: TaskID | None = None):
    with Session() as db:
        query = select(Dataset).join(TaskVersion)
        if task_id:
            query = query.where(TaskVersion.task_id == task_id)
        return [dataset_data(db, item, True) for item in db.scalars(query.order_by(Dataset.created_at))]


def projects_data(db, project):
    experiments = db.scalars(
        select(Experiment).where(Experiment.project_id == project.id).order_by(Experiment.created_at.desc())
    ).all()
    return {
        **fields(project, "id name task_id created_at"),
        "experiments": [
            {"id": exp.id, "state": exp.state, "mode": exp.config["mode"], "created_at": exp.created_at}
            for exp in experiments
        ],
    }


@app.get(V1 + "/projects")
def projects():
    with Session() as db:
        return [projects_data(db, p) for p in db.scalars(select(Project).order_by(Project.created_at.desc()))]


@app.post(V1 + "/projects", status_code=201)
def create_project(body: CreateProject):
    with Session.begin() as db:
        project = Project(name=body.name, task_id=body.task_id)
        db.add(project)
        db.flush()
        instruction = body.instruction or TASKS[project.task_id].instruction
        prompt = Prompt(
            project_id=project.id,
            instruction=instruction,
            normalized_hash=digest(normalized(instruction)),
            strategy="baseline",
            rationale="Initial project instruction.",
        )
        db.add(prompt)
        db.flush()
        return {**projects_data(db, project), "baseline": prompt_data(prompt)}


@app.get(V1 + "/projects/{project_id}")
def project(project_id: UUID):
    with Session() as db:
        return projects_data(db, required(db, Project, project_id))


@app.get(V1 + "/projects/{project_id}/prompts")
def prompts(project_id: UUID):
    with Session() as db:
        required(db, Project, project_id)
        return [
            prompt_data(row)
            for row in db.scalars(
                select(Prompt).where(Prompt.project_id == str(project_id)).order_by(Prompt.created_at)
            )
        ]


@app.post(V1 + "/projects/{project_id}/prompts", status_code=201)
def edit_prompt(project_id: UUID, body: CreatePrompt):
    with Session.begin() as db:
        project = required(db, Project, project_id)
        parent = required(db, Prompt, body.parent_id)
        if parent.project_id != project.id:
            fail(409, "prompt_project_mismatch", "Select a parent version belonging to this project.")
        fingerprint = digest(normalized(body.instruction))
        if fingerprint == parent.normalized_hash:
            return prompt_data(parent)
        prompt = Prompt(
            project_id=project.id,
            parent_id=parent.id,
            instruction=body.instruction,
            normalized_hash=fingerprint,
            strategy="manual_edit",
            rationale="Edited in Task Lab.",
        )
        db.add(prompt)
        db.flush()
        return prompt_data(prompt)


def start_response(db, experiment):
    job = db.scalar(select(Job).where(Job.experiment_id == experiment.id, Job.kind == "evolution"))
    return {"experiment_id": experiment.id, "job_id": job.id, "state": experiment.state}


@app.post(V1 + "/experiments", status_code=202)
def start(body: Start, idempotency_key: Annotated[str | None, Header(max_length=100)] = None):
    fingerprint = digest(body.model_dump(mode="json"))
    try:
        with Session.begin() as db:
            if idempotency_key:
                previous = db.scalar(select(Experiment).where(Experiment.idempotency_key == idempotency_key))
                if previous:
                    if previous.payload_hash != fingerprint:
                        fail(409, "idempotency_conflict", "Use a new key for a different experiment.")
                    return start_response(db, previous)
            project = required(db, Project, body.project_id)
            baseline = required(db, Prompt, body.baseline_prompt_id)
            dataset = required(db, Dataset, body.dataset_id)
            task = db.get(TaskVersion, dataset.task_version_id)
            if baseline.project_id != project.id or task.task_id != project.task_id:
                fail(
                    409,
                    "incompatible_inputs",
                    "The dataset and baseline must belong to the selected task and project.",
                )
            provider = next(p for p in provider_options() if p["id"] == body.inference.provider)
            if body.inference.model not in provider["models"]:
                fail(409, "provider_unavailable", "Select a configured provider and model.")
            if provider["id"] == "gemini" and not body.confirm_live:
                fail(
                    409,
                    "live_confirmation_required",
                    "Confirm that the benchmark inputs can be sent to Gemini.",
                )
            snapshot = {
                "task_id": task.task_id,
                "task_version": task.version,
                "dataset_version": dataset.version,
                "manifest_hash": dataset.manifest_hash,
                "evaluator_version": task.evaluator_version,
                "policy": POLICY,
                "generator_version": GENERATOR,
                "baseline_prompt_hash": baseline.normalized_hash,
                "inference": body.inference.model_dump(),
                "evolution": body.evolution.model_dump(),
                "budget": body.budget.model_dump(),
                "mode": provider["mode"],
                "generator": {
                    "provider": provider["id"],
                    "model": body.inference.model,
                    "max_output_tokens": 4096,
                },
            }
            experiment = Experiment(
                project_id=project.id,
                baseline_id=baseline.id,
                dataset_id=dataset.id,
                state="queued",
                config=snapshot,
                config_hash=digest(snapshot),
                idempotency_key=idempotency_key,
                payload_hash=fingerprint,
            )
            db.add(experiment)
            db.flush()
            db.add(Job(experiment_id=experiment.id, kind="evolution", status="queued"))
            message(db, experiment, "queued")
            db.flush()
            return start_response(db, experiment)
    except IntegrityError:
        with Session() as db:
            previous = (
                db.scalar(select(Experiment).where(Experiment.idempotency_key == idempotency_key))
                if idempotency_key
                else None
            )
            if previous and previous.payload_hash == fingerprint:
                return start_response(db, previous)
        fail(409, "idempotency_conflict", "Use a new key for a different experiment.")


@app.get(V1 + "/experiments/{experiment_id}")
def experiment_status(experiment_id: UUID):
    with Session() as db:
        return state_data(db, required(db, Experiment, experiment_id))


@app.get(V1 + "/experiments/{experiment_id}/rounds")
def rounds(experiment_id: UUID):
    with Session() as db:
        experiment = required(db, Experiment, experiment_id)
        rows = db.scalars(
            select(Round).where(Round.experiment_id == experiment.id).order_by(Round.ordinal)
        ).all()
        result = []
        for row in rows:
            candidates = db.scalars(
                select(Candidate).where(Candidate.round_id == row.id).order_by(Candidate.ordinal)
            )
            result.append(
                {
                    **fields(row, "id ordinal previous_champion_id chosen_prompt_id decision"),
                    "candidates": [
                        fields(item, "id prompt_id ordinal status reason targeted_codes")
                        for item in candidates
                    ],
                }
            )
        return result


def holdout_visibility(exp, split):
    if split == "holdout" and (exp.state != "completed" or exp.locked_at is None):
        fail(404, "not_found", "The requested resource was not found.")


@app.get(V1 + "/experiments/{experiment_id}/evaluations")
def evaluations(experiment_id: UUID, split: Split | None = None):
    with Session() as db:
        exp = required(db, Experiment, experiment_id)
        holdout_visibility(exp, split)
        query = select(Evaluation).where(Evaluation.experiment_id == exp.id)
        if split:
            query = query.where(Evaluation.split == split)
        if exp.state != "completed":
            query = query.where(Evaluation.split != "holdout")
        return [
            evaluation_data(db, evaluation)
            for evaluation in db.scalars(query.order_by(Evaluation.created_at))
        ]


@app.get(V1 + "/evaluations/{evaluation_id}/cases")
def cases(
    evaluation_id: UUID,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=50)] = 24,
):
    with Session() as db:
        evaluation = required(db, Evaluation, evaluation_id)
        exp = required(db, Experiment, evaluation.experiment_id)
        holdout_visibility(exp, evaluation.split)
        query = (
            select(CaseResult, DatasetCase)
            .join(DatasetCase)
            .where(CaseResult.evaluation_id == evaluation.id)
            .order_by(DatasetCase.case_key)
            .offset(offset)
            .limit(limit)
        )
        result = []
        for row, case in db.execute(query):
            attempts = db.scalars(
                select(Attempt)
                .where(Attempt.evaluation_id == evaluation.id, Attempt.case_id == case.id)
                .order_by(Attempt.ordinal)
            ).all()
            result.append(
                {
                    **fields(row, "id status response_text parsed score failure_codes"),
                    "case_key": case.case_key,
                    "input": case.input_json,
                    "reference": case.reference,
                    "tags": case.tags,
                    "attempts": [
                        fields(a, "ordinal request_hash latency_ms status error_code usage metadata_json")
                        for a in attempts
                    ],
                }
            )
        return {"mode": exp.config["mode"], "split": evaluation.split, "offset": offset, "items": result}


# Mutations take locks in worker order (job, then experiment) to fence concurrent state transitions.
def job_and_experiment(db, experiment_id, kind=None):
    query = (
        select(Job).where(Job.experiment_id == str(experiment_id)).order_by(Job.created_at.desc()).limit(1)
    )
    if kind:
        query = query.where(Job.kind == kind)
    job = db.scalar(query.with_for_update())
    return job, required(db, Experiment, experiment_id, lock=True)


@app.post(V1 + "/experiments/{experiment_id}/cancel")
def cancel(experiment_id: UUID):
    for _ in range(2):
        with Session.begin() as db:
            job, exp = job_and_experiment(db, experiment_id)
            if exp.state in ("canceling", "canceled"):
                return state_data(db, exp)
            if exp.state not in ACTIVE or not job:
                fail(409, "invalid_state", "Only active experiments can be canceled.")
            if exp.state == "verifying_holdout" and job.kind != "holdout":
                # Verification inserted its job while this request waited for the experiment lock.
                continue
            job.cancel_requested = True
            if job.status == "queued":
                job.status = exp.state = "canceled"
                job.last_error = exp.last_error = "canceled"
            else:
                exp.state = "canceling"
            message(db, exp, "cancel_requested")
            return state_data(db, exp)
    fail(409, "job_changed", "The active job changed. Retry cancellation.")


@app.post(V1 + "/experiments/{experiment_id}/lock")
def lock(experiment_id: UUID):
    with Session.begin() as db:
        _, exp = job_and_experiment(db, experiment_id, "evolution")
        if exp.locked_at:
            return state_data(db, exp)
        if exp.state != "awaiting_lock":
            fail(409, "invalid_state", "Wait for a complete champion before locking.")
        exp.locked_at = now()
        exp.state = "locked"
        message(db, exp, "finalist_locked", finalist_id=exp.finalist_id)
        return state_data(db, exp)


class Verify(Input):
    resume: bool = False


@app.post(V1 + "/experiments/{experiment_id}/holdout", status_code=202)
def verify(experiment_id: UUID, body: Verify | None = None):
    with Session.begin() as db:
        job, exp = job_and_experiment(db, experiment_id, "holdout")
        if job is None:
            # The experiment lock serializes competing inserts when no holdout job yet exists.
            job = db.scalar(select(Job).where(Job.experiment_id == exp.id, Job.kind == "holdout"))
        if job:
            if body and body.resume and job.status in ("failed", "canceled"):
                used = db.scalar(
                    select(func.count()).select_from(Attempt).where(Attempt.experiment_id == exp.id)
                )
                evaluation_ids = select(Evaluation.id).where(
                    Evaluation.experiment_id == exp.id, Evaluation.split == "holdout"
                )
                successful = db.scalar(
                    select(func.count())
                    .select_from(CaseResult)
                    .where(CaseResult.evaluation_id.in_(evaluation_ids), CaseResult.status != "error")
                )
                required_cases = 6 if exp.baseline_id == exp.finalist_id else 12
                if exp.config["budget"]["max_provider_attempts"] - used < required_cases - successful:
                    fail(
                        409,
                        "budget_exhausted",
                        "The original attempt budget cannot finish this verification.",
                    )
                db.execute(
                    delete(CaseResult).where(
                        CaseResult.evaluation_id.in_(evaluation_ids), CaseResult.status == "error"
                    )
                )
                job.status = "queued"
                job.cancel_requested = False
                job.started_at = None
                job.last_error = exp.last_error = None
                exp.state = "verifying_holdout"
                message(db, exp, "holdout_resumed")
            return {"experiment_id": exp.id, "job_id": job.id, "state": exp.state}
        if exp.state != "locked":
            fail(409, "invalid_state", "Lock the finalist before requesting holdout verification.")
        job = Job(experiment_id=exp.id, kind="holdout", status="queued")
        db.add(job)
        exp.state = "verifying_holdout"
        message(db, exp, "holdout_queued")
        db.flush()
        return {"experiment_id": exp.id, "job_id": job.id, "state": exp.state}


def report_data(db, exp):
    if exp.state != "completed" or not exp.locked_at:
        fail(409, "report_unavailable", "The report is available after complete locked verification.")
    rows = db.scalars(
        select(Evaluation).where(Evaluation.experiment_id == exp.id, Evaluation.split == "holdout")
    ).all()
    versions = {row.prompt_id: row for row in rows}
    baseline, finalist = versions[exp.baseline_id], versions[exp.finalist_id]
    b, f = evaluation_data(db, baseline), evaluation_data(db, finalist)

    def pass_map(evaluation):
        return {
            case.case_key: bool(result.score.get("passed"))
            for result, case in db.execute(
                select(CaseResult, DatasetCase)
                .join(DatasetCase)
                .where(CaseResult.evaluation_id == evaluation.id)
                .order_by(DatasetCase.case_key)
            )
        }

    before, after = pass_map(baseline), pass_map(finalist)
    paired = {"both_pass": 0, "baseline_only": 0, "finalist_only": 0, "both_fail": 0}
    paired_cases = []
    for case_key, baseline_passed in before.items():
        finalist_passed = after[case_key]
        outcome = (
            ("both_pass" if finalist_passed else "baseline_only")
            if baseline_passed
            else ("finalist_only" if finalist_passed else "both_fail")
        )
        paired[outcome] += 1
        paired_cases.append(
            {
                "case_key": case_key,
                "baseline_passed": baseline_passed,
                "finalist_passed": finalist_passed,
                "outcome": outcome,
            }
        )
    generator = db.scalars(
        select(Attempt).where(Attempt.experiment_id == exp.id, Attempt.purpose == "candidate_generation")
    ).all()
    return {
        "experiment": state_data(db, exp),
        "mode": exp.config["mode"],
        "baseline": b,
        "finalist": f,
        "tested_prompt": prompt_data(db.get(Prompt, exp.finalist_id)),
        "paired": paired,
        "paired_cases": paired_cases,
        "changed_cases": [
            {"case_key": row["case_key"], "outcome": row["outcome"]}
            for row in paired_cases
            if row["baseline_passed"] != row["finalist_passed"]
        ],
        "same_prompt": exp.baseline_id == exp.finalist_id,
        "delta_percentage_points": round(
            (f["metrics"]["strict_rate"] - b["metrics"]["strict_rate"]) * 100, 2
        ),
        "generator": {
            "attempts": len(generator),
            "observed_latency_ms": [a.latency_ms for a in generator],
            "reported_usage": [a.usage for a in generator],
        },
        "limitations": "Six draft synthetic holdout cases per task. One case is about 16.7 percentage points.",
    }


@app.get(V1 + "/experiments/{experiment_id}/report")
def report(experiment_id: UUID):
    with Session() as db:
        return report_data(db, required(db, Experiment, experiment_id))


def spreadsheet_text(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


@app.get(V1 + "/experiments/{experiment_id}/export")
def export(experiment_id: UUID, format: Literal["json", "csv"] = "json"):
    from fastapi.encoders import jsonable_encoder

    with Session() as db:
        data = report_data(db, required(db, Experiment, experiment_id))
    name = f"prometheus-{experiment_id}.{format}"
    headers = {"Content-Disposition": f'attachment; filename="{name}"'}
    if format == "json":
        return JSONResponse(jsonable_encoder(data), headers=headers)
    stream = io.StringIO()
    writer = csv.writer(stream)
    columns = (
        "mode",
        "experiment_id",
        "version",
        "provider",
        "model",
        "config_hash",
        "manifest_hash",
        "strict_passes",
        "scheduled",
        "delta_percentage_points",
        "tested_prompt",
    )
    writer.writerow(columns)
    for version in ("baseline", "finalist"):
        row = data[version]
        writer.writerow(
            [
                spreadsheet_text(cell)
                for cell in (
                    data["mode"],
                    str(experiment_id),
                    version,
                    row["provider"],
                    row["model"],
                    row["config_hash"],
                    data["experiment"]["config"]["manifest_hash"],
                    row["metrics"]["passed"],
                    row["metrics"]["scheduled"],
                    data["delta_percentage_points"],
                    data["tested_prompt"]["instruction"] if version == "finalist" else "",
                )
            ]
        )
    return Response(stream.getvalue(), media_type="text/csv", headers=headers)
