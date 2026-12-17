from collections import Counter
from statistics import median

from sqlalchemy import select

from .db import Attempt, CaseResult, DatasetCase


def summarize(db, evaluation):
    rows = db.execute(
        select(CaseResult, DatasetCase).join(DatasetCase).where(CaseResult.evaluation_id == evaluation.id)
    ).all()
    attempts = db.scalars(select(Attempt).where(Attempt.evaluation_id == evaluation.id)).all()
    received = [row for row, _ in rows if row.status in ("scored", "refused")]
    scored = [row for row in received if row.status == "scored"]
    passing = sum(row.score.get("passed", False) for row in scored)
    schema_valid = sum(row.score.get("schema_valid", False) for row in scored)
    complete = len(received) == evaluation.scheduled
    failures = Counter(code for row, _ in rows for code in row.failure_codes)
    challenge = [
        row for row, case in rows if "challenge" in case.tags and row.status in ("scored", "refused")
    ]
    durations = [
        row.latency_ms for row in attempts if row.status in ("ok", "refused") and row.latency_ms is not None
    ]
    usage = {}
    for direction in ("input", "output"):
        values = [
            attempt.usage[direction]
            for attempt in attempts
            if attempt.usage and attempt.usage.get(direction) is not None
        ]
        usage[direction] = {"total": sum(values) if values else None, "reported_calls": len(values)}
    fields = [value for row in scored for value in row.score.get("field_matches", {}).values()]
    return {
        "scheduled": evaluation.scheduled,
        "received": len(received),
        "scored": len(scored),
        "passed": passing,
        "strict_rate": passing / evaluation.scheduled if complete else None,
        "schema_valid": schema_valid,
        "format_rate": schema_valid / len(received) if received else None,
        "complete": complete,
        "failure_counts": dict(failures),
        "attempt_count": len(attempts),
        "provider_errors": failures.get("provider_error", 0),
        "refusals": failures.get("provider_refusal", 0),
        "field_matches": {"matched": sum(fields), "total": len(fields)},
        "challenge": {
            "passed": sum(row.score.get("passed", False) for row in challenge),
            "received": len(challenge),
        },
        "latency_ms": {"median": median(durations) if durations else None, "samples": len(durations)},
        "tokens": usage,
    }
