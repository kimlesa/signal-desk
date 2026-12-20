"""Generate small local smoke-test and rollback evidence from published releases."""
import json
import os
import statistics
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
from pipeline.store import ROOT, STATE, read_json
from pipeline.steps import rollback

OUT = ROOT / "artifacts"
OUT.mkdir(exist_ok=True)
log = OUT / "requests.jsonl"
log.write_text("", encoding="utf-8")
os.environ["SIGNAL_LOG"] = str(log)
initial = read_json(STATE / "active.json")["version"]
evidence = []


def smoke(version, all_cases=False):
    rollback(version)
    with TestClient(app) as client:
        health = client.get("/health")
        info = client.get("/version")
        assert health.status_code == info.status_code == 200 and info.json()["version"] == version
        texts = ["Перевод завис и не зачисляется"]
        if all_cases:
            texts += ["Звонили мошенники и просили пароль", "Банкомат не отдал наличные",
                      "Не могу войти после смены телефона", "", "x" * 501, 42]
        results = []
        for text in texts:
            response = client.post("/predict", json={"text": text})
            expected_status = 422 if text in ("", 42) or len(str(text)) > 500 else 200
            assert response.status_code == expected_status
            results.append({"status": response.status_code, "response": response.json()})
        evidence.append({"version": version, "health": health.json(), "requests": results})


try:
    smoke("candidate-v2", all_cases=True)
    smoke("baseline-v1")
    smoke("candidate-v2")
finally:
    rollback(initial)

events = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
times = sorted(row["latency_ms"] for row in events)
summary = {"requests": len(events),
           "median_ms": statistics.median(times),
           "p95_ms": times[min(len(times) - 1, int(0.95 * len(times)))],
           "http_422": sum(row["status"] == 422 for row in events),
           "http_5xx": sum(row["status"] >= 500 for row in events)}
(OUT / "smoke_rollback.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2))
(OUT / "monitoring.json").write_text(json.dumps(summary, indent=2))
print(summary)
