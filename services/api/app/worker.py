import asyncio
import logging
import random
from contextlib import contextmanager, suppress
from datetime import timedelta

from sqlalchemy import func, or_, select, update

from .db import (
    Attempt,
    Candidate,
    CaseResult,
    DatasetCase,
    Evaluation,
    Event,
    Experiment,
    Job,
    Prompt,
    Round,
    Session,
    new_id,
    now,
)
from .evolution import CANDIDATE_SCHEMA, POLICY, choose_candidate, proposals
from .metrics import summarize
from .providers import EVALUATION_ENVELOPE, GENERATION_ENVELOPE, Request, generate, get_provider
from .tasks import TASKS, digest, normalized

LEASE_SECONDS = 20
HOLDOUT_RESERVE = 12
RESOURCE_STOPS = {"attempt_budget", "deadline"}
LOG = logging.getLogger(__name__)


class Halt(Exception):
    pass


class LeaseExpired(Exception):
    pass


def event(db, experiment, name, **payload):
    db.add(Event(experiment_id=experiment.id, event_type=name, payload=payload))


def claim(worker_id):
    with Session.begin() as db:
        job = db.scalar(
            select(Job)
            .where(or_(Job.status == "queued", (Job.status == "running") & (Job.lease_until < now())))
            .order_by(Job.created_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if job is None:
            return None
        if job.status == "running":
            db.execute(
                update(Attempt)
                .where(Attempt.experiment_id == job.experiment_id, Attempt.status == "started")
                .values(status="interrupted", error_code="lease_expired")
            )
        job.status = "running"
        job.worker_id = worker_id
        job.lease_token = new_id()
        job.started_at = job.started_at or now()
        job.heartbeat_at = now()
        job.lease_until = now() + timedelta(seconds=LEASE_SECONDS)
        return job


class Run:
    def __init__(self, job):
        self.job = job
        with self.transaction() as (_, __, experiment):
            self.config = experiment.config
            self.experiment_id = experiment.id
            self.baseline_id = experiment.baseline_id
            self.dataset_id = experiment.dataset_id
            self.finalist_id = experiment.finalist_id
        self.budget = self.config["budget"]
        self.task_id = self.config["task_id"]
        self.inference = self.config["inference"]
        self.provider = get_provider(self.inference["provider"])

    @contextmanager
    def transaction(self):
        with Session.begin() as db:
            job = db.scalar(select(Job).where(Job.id == self.job.id).with_for_update())
            if job.lease_token != self.job.lease_token or job.status != "running" or job.lease_until <= now():
                raise LeaseExpired
            yield db, job, db.get(Experiment, job.experiment_id)

    def check(self, job):
        if job.cancel_requested:
            raise Halt("canceled")
        if now() >= job.started_at + timedelta(seconds=self.budget["max_wall_seconds"]):
            raise Halt("deadline")

    def check_progress(self):
        with self.transaction() as (_, job, __):
            self.check(job)

    async def heartbeat(self):
        while True:
            await asyncio.sleep(4)
            with self.transaction() as (_, job, __):
                job.heartbeat_at = now()
                job.lease_until = now() + timedelta(seconds=LEASE_SECONDS)

    async def call(self, request, evaluation_id=None, case_id=None):
        fingerprint = digest(request.fingerprint_data())
        for retry in range(2):
            with self.transaction() as (db, job, _):
                self.check(job)
                used = db.scalar(
                    select(func.count())
                    .select_from(Attempt)
                    .where(Attempt.experiment_id == self.experiment_id)
                )
                reserve = HOLDOUT_RESERVE if job.kind == "evolution" else 0
                if used >= self.budget["max_provider_attempts"] - reserve:
                    raise Halt("attempt_budget")
                attempt = Attempt(
                    experiment_id=self.experiment_id,
                    evaluation_id=evaluation_id,
                    case_id=case_id,
                    purpose=request.purpose,
                    request_hash=fingerprint,
                    ordinal=used + 1,
                    status="started",
                )
                db.add(attempt)
                db.flush()
                attempt_id = attempt.id
            pending = asyncio.create_task(generate(self.provider, request))
            try:
                while not pending.done():
                    done, _ = await asyncio.wait((pending,), timeout=0.4)
                    if not done:
                        self.check_progress()
                result, error, latency = pending.result()
            except (Halt, LeaseExpired) as exc:
                pending.cancel()
                with suppress(asyncio.CancelledError):
                    await pending
                if isinstance(exc, Halt):
                    with self.transaction() as (db, _, __):
                        attempt = db.get(Attempt, attempt_id)
                        attempt.status = "interrupted"
                        attempt.error_code = str(exc)
                raise
            with self.transaction() as (db, _, __):
                attempt = db.get(Attempt, attempt_id)
                attempt.latency_ms = latency
                if error:
                    attempt.status = "error"
                    attempt.error_code = error.code
                else:
                    attempt.status = "refused" if result.refused else "ok"
                    attempt.usage = result.usage
                    attempt.metadata_json = result.metadata
            if not error or not error.transient or retry:
                return result, error
            await asyncio.sleep(0.15 + random.random() * 0.15)

    def state(self, state):
        with self.transaction() as (db, job, exp):
            self.check(job)
            if exp.state != state:
                exp.state = state
                event(db, exp, state)

    def request(self, purpose, system, payload, schema, fixture=None, instruction=None):
        return Request(
            purpose,
            system,
            payload,
            schema,
            self.inference["model"],
            self.inference["temperature"],
            self.inference["max_output_tokens"]
            if purpose == "evaluation"
            else self.config["generator"]["max_output_tokens"],
            self.budget["timeout_seconds"],
            fixture or {},
            instruction,
        )

    async def evaluate_case(self, prompt, evaluation_id, case):
        schema = TASKS[self.task_id].output.model_json_schema()
        # The fixed system envelope and task schema remain constant across all prompt versions.
        req = self.request(
            "evaluation",
            EVALUATION_ENVELOPE,
            {"case_input": case.input_json},
            schema,
            {"case_key": case.case_key, "reference": case.reference},
            instruction=prompt.instruction,
        )
        result, error = await self.call(req, evaluation_id, case.id)
        from .tasks import score

        with self.transaction() as (db, job, _):
            if error:
                parsed, details, failures = None, {}, ["provider_error"]
                status = "error"
            else:
                parsed, details, failures = score(self.task_id, result.text, case.reference, result.refused)
                status = "refused" if result.refused else "scored"
            db.add(
                CaseResult(
                    evaluation_id=evaluation_id,
                    case_id=case.id,
                    status=status,
                    response_text=result.text if result else None,
                    parsed=parsed,
                    score=details,
                    failure_codes=failures,
                )
            )
            job.progress = {**job.progress, "cases_recorded": job.progress.get("cases_recorded", 0) + 1}
        if error and error.permanent:
            raise Halt(f"provider_{error.code}")

    def evaluation(self, db, prompt_id, split):
        return db.scalar(
            select(Evaluation).where(
                Evaluation.experiment_id == self.experiment_id,
                Evaluation.prompt_id == prompt_id,
                Evaluation.split == split,
            )
        )

    async def evaluate(self, prompt_id, split):
        with self.transaction() as (db, job, exp):
            self.check(job)
            prompt = db.get(Prompt, prompt_id)
            cases = db.scalars(
                select(DatasetCase)
                .where(DatasetCase.dataset_id == self.dataset_id, DatasetCase.split == split)
                .order_by(DatasetCase.case_key)
            ).all()
            evaluation = self.evaluation(db, prompt_id, split)
            if evaluation is None:
                evaluation = Evaluation(
                    experiment_id=self.experiment_id,
                    prompt_id=prompt_id,
                    split=split,
                    provider=self.inference["provider"],
                    model=self.inference["model"],
                    config_hash=exp.config_hash,
                    scheduled=len(cases),
                )
                db.add(evaluation)
                db.flush()
            found = set(
                db.scalars(select(CaseResult.case_id).where(CaseResult.evaluation_id == evaluation.id))
            )
        pending = [case for case in cases if case.id not in found]
        concurrency = self.budget["concurrency"]
        for offset in range(0, len(pending), concurrency):
            self.check_progress()
            batch = pending[offset : offset + concurrency]
            outcomes = await asyncio.gather(
                *(self.evaluate_case(prompt, evaluation.id, case) for case in batch), return_exceptions=True
            )
            for error in outcomes:
                if isinstance(error, BaseException):
                    raise error
        with self.transaction() as (db, _, __):
            return summarize(db, evaluation)

    def feedback(self, db, champion):
        evaluation = self.evaluation(db, champion, "train")
        rows = db.execute(
            select(CaseResult, DatasetCase)
            .join(DatasetCase)
            .where(
                CaseResult.evaluation_id == evaluation.id,
                DatasetCase.split == "train",
                CaseResult.status == "scored",
            )
            .order_by(DatasetCase.case_key)
        ).all()
        return [
            {
                "case": case.case_key,
                "input": case.input_json,
                "expected": case.reference,
                "observed": (result.response_text or "")[:600],
                "codes": result.failure_codes,
            }
            for result, case in rows
            if result.failure_codes
        ][:6]

    async def make_round(self, ordinal, champion):
        with self.transaction() as (db, _, __):
            found = db.scalar(
                select(Round).where(Round.experiment_id == self.experiment_id, Round.ordinal == ordinal)
            )
            if found:
                return found
            prompt = db.get(Prompt, champion)
            previously_seen = set(
                db.scalars(
                    select(Prompt.normalized_hash)
                    .join(Candidate, Candidate.prompt_id == Prompt.id)
                    .join(Round)
                    .where(Round.experiment_id == self.experiment_id)
                )
            )
            previously_seen.update((prompt.normalized_hash, db.get(Prompt, self.baseline_id).normalized_hash))
            payload = {
                "instruction": prompt.instruction,
                "task": TASKS[self.task_id].public(self.task_id),
                "train_failures": self.feedback(db, champion),
                "limit": self.config["evolution"]["candidates_per_round"],
            }
        req = self.request("candidate_generation", GENERATION_ENVELOPE, payload, CANDIDATE_SCHEMA)
        result, error = await self.call(req)
        if error and error.permanent:
            raise Halt(f"provider_{error.code}")
        if error:
            drafts = [(None, "generator_provider_error")]
        elif result.refused:
            drafts = [(None, "generator_refusal")]
        else:
            drafts = proposals(result.text, payload["limit"], previously_seen)
        with self.transaction() as (db, job, exp):
            self.check(job)
            run_round = Round(
                experiment_id=self.experiment_id, ordinal=ordinal, previous_champion_id=champion, decision={}
            )
            db.add(run_round)
            db.flush()
            for index, (draft, reason) in enumerate(drafts, start=1):
                prompt_id = None
                if draft:
                    candidate = Prompt(
                        project_id=exp.project_id,
                        parent_id=champion,
                        instruction=draft.instruction.strip(),
                        normalized_hash=digest(normalized(draft.instruction)),
                        strategy=draft.strategy,
                        rationale=draft.rationale,
                    )
                    db.add(candidate)
                    db.flush()
                    prompt_id = candidate.id
                db.add(
                    Candidate(
                        round_id=run_round.id,
                        ordinal=index,
                        prompt_id=prompt_id,
                        reason=reason,
                        status="pending" if draft else "rejected",
                        targeted_codes=draft.targeted_failure_codes if draft else [],
                    )
                )
            return run_round

    async def evolve(self):
        self.state("evaluating_baseline")
        baseline_train = await self.evaluate(self.baseline_id, "train")
        baseline_val = await self.evaluate(self.baseline_id, "validation")
        if not baseline_train["complete"] or not baseline_val["complete"]:
            raise Halt("baseline_incomplete")
        self.state("evolving")
        champion, champion_metrics = self.baseline_id, baseline_val
        reason = "round_limit"
        try:
            for ordinal in range(1, self.config["evolution"]["max_rounds"] + 1):
                if champion_metrics["passed"] == champion_metrics["scheduled"]:
                    reason = "perfect_validation"
                    break
                run_round = await self.make_round(ordinal, champion)
                with self.transaction() as (db, _, __):
                    candidates = db.scalars(
                        select(Candidate)
                        .where(Candidate.round_id == run_round.id)
                        .order_by(Candidate.ordinal)
                    ).all()
                candidates = [candidate for candidate in candidates if candidate.prompt_id]
                interrupted = None
                for candidate in candidates:
                    try:
                        await self.evaluate(candidate.prompt_id, "train")
                        await self.evaluate(candidate.prompt_id, "validation")
                    except Halt as exc:
                        if str(exc) not in RESOURCE_STOPS:
                            raise
                        interrupted = str(exc)
                        break
                with self.transaction() as (db, job, exp):
                    if job.cancel_requested:
                        raise Halt("canceled")
                    ranking = []
                    for candidate in candidates:
                        prompt_id = candidate.prompt_id
                        train = self.evaluation(db, prompt_id, "train")
                        validation = self.evaluation(db, prompt_id, "validation")
                        train_metrics = summarize(db, train) if train else {"complete": False}
                        validation_metrics = summarize(db, validation) if validation else {"complete": False}
                        ranking.append(
                            (
                                db.get(Prompt, prompt_id),
                                {
                                    **validation_metrics,
                                    "complete": train_metrics["complete"] and validation_metrics["complete"],
                                },
                            )
                        )
                    best, decisions = choose_candidate(
                        ranking, baseline_val["schema_valid"], champion_metrics["passed"]
                    )
                    for candidate in candidates:
                        decision = decisions[candidate.prompt_id]
                        row = db.get(Candidate, candidate.id)
                        row.status = "incomplete" if decision == "incomplete" else "evaluated"
                        if decision == "selected":
                            row.status = "selected"
                        row.reason = decision
                    current = db.get(Round, run_round.id)
                    current.chosen_prompt_id = best.id if best else champion
                    current.decision = {
                        "policy": POLICY,
                        "candidates": decisions,
                        "validation_size": 6,
                        "tie_break": "strict passes, schema-valid count, shorter prompt, stable ID",
                    }
                    if best:
                        champion = best.id
                        champion_metrics = summarize(db, self.evaluation(db, champion, "validation"))
                        exp.finalist_id = champion
                    if interrupted:
                        reason = interrupted
                        break
                    if not best and self.config["evolution"]["stop_on_stagnation"]:
                        reason = "stagnation"
                        break
        except Halt as exc:
            if str(exc) not in RESOURCE_STOPS:
                raise
            reason = str(exc)
        return "awaiting_lock", reason, champion

    async def verify(self):
        self.state("verifying_holdout")
        for prompt_id in dict.fromkeys((self.baseline_id, self.finalist_id)):
            metrics = await self.evaluate(prompt_id, "holdout")
            if not metrics["complete"]:
                raise Halt("holdout_incomplete")
        return "completed", "holdout_verified", self.finalist_id

    def finish(self, state, reason, finalist=None):
        with self.transaction() as (db, job, exp):
            if job.cancel_requested:
                state, reason = "canceled", "canceled"
            if state in ("awaiting_lock", "completed"):
                job.status = "finished"
                exp.finalist_id = finalist
            else:
                job.status = state
                job.last_error = exp.last_error = reason
            exp.state = state
            if job.kind == "evolution":
                exp.stop_reason = reason
            job.lease_until = None
            event(db, exp, state, reason=reason)


async def run_job(job):
    run = Run(job)
    heartbeat = asyncio.create_task(run.heartbeat())
    try:
        result = await (run.evolve() if job.kind == "evolution" else run.verify())
        run.finish(*result)
    except Halt as exc:
        run.finish("canceled" if str(exc) == "canceled" else "failed", str(exc))
    except LeaseExpired:
        LOG.warning("Lease lost for job %s", job.id)
    except Exception:
        LOG.exception("Unexpected worker failure in job %s", job.id)
        with suppress(LeaseExpired):
            run.finish("failed", "internal_worker_error")
    finally:
        heartbeat.cancel()
        with suppress(asyncio.CancelledError, LeaseExpired):
            await heartbeat


async def main():
    worker_id = new_id()
    while True:
        try:
            job = claim(worker_id)
            if job:
                await run_job(job)
            else:
                await asyncio.sleep(0.45)
        except Exception:
            LOG.exception("Worker poll failed")
            await asyncio.sleep(2)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
