"""Run real Airflow success, blocked and repeat checks in one process."""
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

# Register FAB auth tables before DAG.test replaces an existing DagRun (Airflow 2.10).
from airflow.providers.fab.auth_manager import models as _fab_models

from dags.signal_desk import dag

state = Path(os.environ["SIGNAL_STATE"])


def test(day, variant):
    execution_date = datetime(2025, 1, day, tzinfo=timezone.utc)
    print(f"=== DAG TEST {variant} {execution_date}", flush=True)
    run = dag.test(execution_date=execution_date, run_conf={"variant": variant})
    key = "airflow-" + hashlib.sha256(run.run_id.encode()).hexdigest()[:16]
    print(f"DAG RESULT {variant}: {run.state}; key={key}", flush=True)
    return run, key


first, good_key = test(2, "candidate")
assert first.state == "success"
report_path = state / "runs" / good_key / "published.json"
before = json.loads(report_path.read_text())
bad, bad_key = test(3, "degraded")
assert bad.state == "failed"
assert not (state / "releases" / bad_key / "release.json").exists()
repeat, repeated_key = test(2, "candidate")
assert repeat.state == "success" and repeated_key == good_key
assert json.loads(report_path.read_text()) == before
print("SUCCESS: failed candidate was blocked and repeat reused the identical release",
      flush=True)
