import os
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
    create_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


def now():
    return datetime.now(UTC)


def new_id():
    return str(uuid4())


engine = create_engine(
    os.getenv("DATABASE_URL", "postgresql+psycopg://prometheus:prometheus-local@localhost:5432/prometheus"),
    pool_pre_ping=True,
    hide_parameters=True,
    connect_args={"options": "-c timezone=UTC"},
)
Session = sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class Record:
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class TaskVersion(Base):
    __tablename__ = "task_versions"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    task_id: Mapped[str] = mapped_column(String(50), index=True)
    version: Mapped[str] = mapped_column(String(20))
    schemas: Mapped[dict] = mapped_column(JSON)
    evaluator_version: Mapped[str] = mapped_column(String(20))
    __table_args__ = (UniqueConstraint("task_id", "version"),)


class Dataset(Record, Base):
    __tablename__ = "datasets"
    task_version_id: Mapped[str] = mapped_column(ForeignKey("task_versions.id"))
    version: Mapped[str] = mapped_column(String(20))
    manifest_hash: Mapped[str] = mapped_column(String(64))
    source: Mapped[str] = mapped_column(String(40))
    __table_args__ = (UniqueConstraint("task_version_id", "version"),)


class DatasetCase(Record, Base):
    __tablename__ = "dataset_cases"
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.id"), index=True)
    case_key: Mapped[str] = mapped_column(String(40))
    split: Mapped[str] = mapped_column(String(12))
    input_json: Mapped[dict] = mapped_column(JSON)
    reference: Mapped[dict] = mapped_column(JSON)
    tags: Mapped[list] = mapped_column(JSON)
    __table_args__ = (
        UniqueConstraint("dataset_id", "case_key"),
        CheckConstraint("split IN ('train','validation','holdout')", name="allowed_case_split"),
    )


class Project(Record, Base):
    __tablename__ = "projects"
    name: Mapped[str] = mapped_column(String(100))
    task_id: Mapped[str] = mapped_column(String(50))


class Prompt(Record, Base):
    __tablename__ = "prompt_versions"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("prompt_versions.id"))
    instruction: Mapped[str] = mapped_column(Text)
    normalized_hash: Mapped[str] = mapped_column(String(64))
    strategy: Mapped[str] = mapped_column(String(40))
    rationale: Mapped[str] = mapped_column(Text)


class Experiment(Record, Base):
    __tablename__ = "experiments"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.id"))
    baseline_id: Mapped[str] = mapped_column(ForeignKey("prompt_versions.id"))
    finalist_id: Mapped[str | None] = mapped_column(ForeignKey("prompt_versions.id"))
    state: Mapped[str] = mapped_column(String(30))
    config: Mapped[dict] = mapped_column(JSON)
    config_hash: Mapped[str] = mapped_column(String(64))
    idempotency_key: Mapped[str | None] = mapped_column(String(100), unique=True)
    payload_hash: Mapped[str] = mapped_column(String(64))
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stop_reason: Mapped[str | None] = mapped_column(String(60))
    last_error: Mapped[str | None] = mapped_column(String(60))


class Round(Record, Base):
    __tablename__ = "evolution_rounds"
    experiment_id: Mapped[str] = mapped_column(ForeignKey("experiments.id"), index=True)
    ordinal: Mapped[int]
    previous_champion_id: Mapped[str] = mapped_column(ForeignKey("prompt_versions.id"))
    chosen_prompt_id: Mapped[str | None] = mapped_column(ForeignKey("prompt_versions.id"))
    decision: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (UniqueConstraint("experiment_id", "ordinal"),)


class Candidate(Record, Base):
    __tablename__ = "experiment_candidates"
    round_id: Mapped[str] = mapped_column(ForeignKey("evolution_rounds.id"), index=True)
    prompt_id: Mapped[str | None] = mapped_column(ForeignKey("prompt_versions.id"))
    ordinal: Mapped[int]
    status: Mapped[str] = mapped_column(String(30))
    reason: Mapped[str | None] = mapped_column(String(60))
    targeted_codes: Mapped[list] = mapped_column(JSON)
    __table_args__ = (UniqueConstraint("round_id", "ordinal"),)


class Evaluation(Record, Base):
    __tablename__ = "evaluations"
    experiment_id: Mapped[str] = mapped_column(ForeignKey("experiments.id"), index=True)
    prompt_id: Mapped[str] = mapped_column(ForeignKey("prompt_versions.id"))
    split: Mapped[str] = mapped_column(String(12))
    provider: Mapped[str] = mapped_column(String(30))
    model: Mapped[str] = mapped_column(String(100))
    config_hash: Mapped[str] = mapped_column(String(64))
    scheduled: Mapped[int]
    __table_args__ = (
        UniqueConstraint("experiment_id", "prompt_id", "split", "config_hash"),
        CheckConstraint("split IN ('train','validation','holdout')", name="allowed_evaluation_split"),
    )


class CaseResult(Record, Base):
    __tablename__ = "case_results"
    evaluation_id: Mapped[str] = mapped_column(ForeignKey("evaluations.id"), index=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("dataset_cases.id"))
    status: Mapped[str] = mapped_column(String(24))
    response_text: Mapped[str | None] = mapped_column(Text)
    parsed: Mapped[dict | None] = mapped_column(JSON)
    score: Mapped[dict] = mapped_column(JSON)
    failure_codes: Mapped[list] = mapped_column(JSON)
    __table_args__ = (UniqueConstraint("evaluation_id", "case_id"),)


class Attempt(Record, Base):
    __tablename__ = "provider_attempts"
    experiment_id: Mapped[str] = mapped_column(ForeignKey("experiments.id"), index=True)
    evaluation_id: Mapped[str | None] = mapped_column(ForeignKey("evaluations.id"))
    case_id: Mapped[str | None] = mapped_column(ForeignKey("dataset_cases.id"))
    purpose: Mapped[str] = mapped_column(String(30))
    request_hash: Mapped[str] = mapped_column(String(64))
    ordinal: Mapped[int]
    status: Mapped[str] = mapped_column(String(20))
    error_code: Mapped[str | None] = mapped_column(String(40))
    latency_ms: Mapped[int | None]
    usage: Mapped[dict | None] = mapped_column(JSON)
    metadata_json: Mapped[dict | None] = mapped_column(JSON)
    __table_args__ = (UniqueConstraint("experiment_id", "ordinal"),)


class Job(Record, Base):
    __tablename__ = "jobs"
    experiment_id: Mapped[str] = mapped_column(ForeignKey("experiments.id"), index=True)
    kind: Mapped[str] = mapped_column(String(12))
    status: Mapped[str] = mapped_column(String(16), index=True)
    worker_id: Mapped[str | None] = mapped_column(String(36))
    lease_token: Mapped[str | None] = mapped_column(String(36))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_requested: Mapped[bool] = mapped_column(default=False)
    progress: Mapped[dict] = mapped_column(JSON, default=dict)
    last_error: Mapped[str | None] = mapped_column(String(60))
    __table_args__ = (UniqueConstraint("experiment_id", "kind"),)


class Event(Record, Base):
    __tablename__ = "experiment_events"
    experiment_id: Mapped[str] = mapped_column(ForeignKey("experiments.id"), index=True)
    event_type: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict] = mapped_column(JSON)
