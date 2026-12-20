#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
docker_bin="$(command -v docker || true)"
if [[ -z "$docker_bin" ]]; then
  docker_bin="$HOME/.docker/bin/docker"
fi
"$docker_bin" info >/dev/null

for img in signal-desk:training signal-desk:airflow-ui signal-desk:1.0; do
  if ! "$docker_bin" image inspect "$img" >/dev/null 2>&1; then
    echo "Missing local image: $img. See the Docker section in README.md."
    exit 1
  fi
done

run_or_start() {
  local name="$1"
  shift
  if "$docker_bin" container inspect "$name" >/dev/null 2>&1; then
    if [[ "$("$docker_bin" inspect -f '{{.State.Running}}' "$name")" != "true" ]]; then
      "$docker_bin" start "$name" >/dev/null
    fi
  else
    "$docker_bin" run --rm -d --name "$name" "$@" >/dev/null
  fi
}

mkdir -p "$root/.state" "$root/.airflow"

run_or_start signal-desk-mlflow-ui \
  -p 127.0.0.1:5001:5000 \
  --mount "type=bind,source=$root,target=$root" -w "$root" \
  signal-desk:training mlflow ui --backend-store-uri "sqlite:///$root/.state/mlflow.db" \
  --host 0.0.0.0 --port 5000 --workers 1

run_or_start signal-desk-airflow-ui \
  -p 127.0.0.1:8085:8080 \
  --mount "type=bind,source=$root,target=$root" -w "$root" \
  -e "AIRFLOW_HOME=$root/.airflow" \
  -e "AIRFLOW__CORE__DAGS_FOLDER=$root/dags" \
  -e AIRFLOW__CORE__LOAD_EXAMPLES=False \
  -e AIRFLOW__CORE__EXECUTOR=SequentialExecutor \
  -e "AIRFLOW__DATABASE__SQL_ALCHEMY_CONN=sqlite:///$root/.airflow/airflow.db" \
  -e AIRFLOW__WEBSERVER__WEB_SERVER_HOST=0.0.0.0 \
  -e AIRFLOW__WEBSERVER__WEB_SERVER_PORT=8080 \
  -e AIRFLOW__WEBSERVER__BASE_URL=http://127.0.0.1:8085 \
  -e AIRFLOW__WEBSERVER__WORKERS=1 \
  -e "SIGNAL_PROJECT_ROOT=$root" -e SIGNAL_PYTHON=/usr/local/bin/python \
  -e "SIGNAL_STATE=$root/.state" \
  signal-desk:airflow-ui airflow standalone

if [[ -f "$root/.state/active.json" ]]; then
  run_or_start signal-desk-live -p 127.0.0.1:8002:8000 \
    --mount "type=bind,source=$root/.state,target=/app/.state,readonly" \
    signal-desk:1.0
  echo "Live demo: http://127.0.0.1:8002"
else
  echo "Trigger a successful DAG run, then rerun this script to start the live demo."
fi

echo "MLflow: http://127.0.0.1:5001/#/experiments/1"
echo "Airflow: http://127.0.0.1:8085 (admin; password in .airflow/standalone_admin_password.txt)"
