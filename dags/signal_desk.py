import hashlib
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from airflow import DAG
from airflow.operators.bash import BashOperator

ROOT = Path(os.environ.get("SIGNAL_PROJECT_ROOT", Path(__file__).resolve().parents[1]))
PYTHON = os.environ.get("SIGNAL_PYTHON", str(ROOT / ".runtime/bin/python"))


def key(run_id):
    return "airflow-" + hashlib.sha256(run_id.encode()).hexdigest()[:16]


with DAG(
    dag_id="signal_desk_release",
    start_date=datetime(2025, 1, 1, tzinfo=timezone.utc),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 1, "retry_delay": timedelta(seconds=5)},
    user_defined_macros={"signal_key": key},
    params={"variant": "candidate"},
    tags=["mlops", "signal-desk"],
) as dag:
    nodes = []
    for step in ["prepare", "evaluate", "validate", "publish"]:
        nodes.append(BashOperator(
            task_id=step,
            bash_command=' "$SIGNAL_PYTHON" -m pipeline ' + step +
                         ' --run-key "$SIGNAL_RUN_KEY" --variant "$SIGNAL_VARIANT"',
            cwd=str(ROOT),
            env={"SIGNAL_PYTHON": PYTHON,
                 "SIGNAL_RUN_KEY": "{{ signal_key(run_id) }}",
                 "SIGNAL_VARIANT": "{{ dag_run.conf.get('variant', params.variant) }}"},
            append_env=True,
        ))
    nodes[0] >> nodes[1] >> nodes[2] >> nodes[3]
