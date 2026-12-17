from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services" / "api"))

from app.seed import dataset_files  # noqa: E402
from app.tasks import TASKS  # noqa: E402

for task in TASKS:
    cases, manifest = dataset_files(task, ROOT / "datasets")
    print(task, len(cases), manifest["sha256"])
