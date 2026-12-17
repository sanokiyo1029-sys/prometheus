import json
import os
import re
from collections import Counter
from pathlib import Path

from sqlalchemy import select

from .db import Dataset, DatasetCase, Session, TaskVersion
from .tasks import SPLITS, TASKS, digest, validate_case


def dataset_files(task_id, root):
    entries = json.loads((root / "source" / f"{task_id}.json").read_text(encoding="utf-8"))
    manifest = json.loads((root / "manifests" / f"{task_id}.json").read_text(encoding="utf-8"))
    if manifest != {
        "task_id": task_id,
        "version": "1.0",
        "source": "synthetic_draft",
        "splits": SPLITS,
        "sha256": digest(entries),
    }:
        raise ValueError(f"Manifest mismatch for {task_id}")
    if Counter(case["split"] for case in entries) != SPLITS:
        raise ValueError(f"Invalid split counts for {task_id}")
    keys = [case["case_key"] for case in entries]
    if len(set(keys)) != len(keys) or any(not re.fullmatch(r"(tc|oe|qa)-[0-9]{3}", key) for key in keys):
        raise ValueError(f"Invalid case IDs for {task_id}")
    inputs = set()
    for case in entries:
        if set(case) != {"case_key", "split", "input", "reference", "tags"}:
            raise ValueError(f"Invalid case fields for {task_id}")
        if not isinstance(case["tags"], list) or any(not isinstance(tag, str) for tag in case["tags"]):
            raise ValueError(f"Invalid case tags for {task_id}")
        fingerprint = digest(case["input"])
        if fingerprint in inputs:
            raise ValueError(f"Duplicate input for {task_id}")
        inputs.add(fingerprint)
        validate_case(task_id, case)
    return entries, manifest


def seed(root=None):
    root = Path(root or os.getenv("DATASET_ROOT") or Path(__file__).resolve().parents[3] / "datasets")
    with Session.begin() as db:
        for task_id, task in TASKS.items():
            entries, manifest = dataset_files(task_id, root)
            key = f"{task_id}:1.0"
            if not db.get(TaskVersion, key):
                db.add(
                    TaskVersion(
                        id=key,
                        task_id=task_id,
                        version="1.0",
                        evaluator_version="1.0",
                        schemas=task.public(task_id),
                    )
                )
                db.flush()
            dataset = db.scalar(
                select(Dataset).where(Dataset.task_version_id == key, Dataset.version == "1.0")
            )
            if dataset:
                if dataset.manifest_hash != manifest["sha256"]:
                    raise ValueError("Existing dataset changed without a new version")
                continue
            dataset = Dataset(
                task_version_id=key,
                version="1.0",
                manifest_hash=manifest["sha256"],
                source=manifest["source"],
            )
            db.add(dataset)
            db.flush()
            for case in entries:
                db.add(
                    DatasetCase(
                        dataset_id=dataset.id,
                        case_key=case["case_key"],
                        split=case["split"],
                        input_json=case["input"],
                        reference=case["reference"],
                        tags=case["tags"],
                    )
                )
    print("Validated and seeded 72 draft synthetic cases.")


if __name__ == "__main__":
    seed()
