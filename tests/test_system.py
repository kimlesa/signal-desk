import csv
import json

import joblib
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.model import build_model
from pipeline.quality import evaluate, gate
from pipeline.store import ROOT, digest, write_json


@pytest.fixture
def model():
    with (ROOT / "data/train.csv").open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    return build_model("candidate").fit([r["text"] for r in rows], [r["label"] for r in rows])


@pytest.fixture
def client(tmp_path, monkeypatch, model):
    import pipeline.store as store
    monkeypatch.setattr(store, "STATE", tmp_path)
    monkeypatch.delenv("SIGNAL_RELEASE", raising=False)
    directory = tmp_path / "releases" / "test-v1"
    directory.mkdir(parents=True)
    joblib.dump(model, directory / "model.joblib")
    write_json(directory / "release.json", {"version": "test-v1",
                                           "model_sha256": digest(directory / "model.joblib")})
    write_json(tmp_path / "active.json", {"version": "test-v1"})
    with TestClient(app) as c:
        yield c


def test_health_and_version(client):
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/version").json()["version"] == "test-v1"


def test_prediction(client):
    response = client.post("/predict", json={"text": "Перевод не дошёл получателю"})
    assert response.status_code == 200
    output = response.json()
    assert output["category"] == "payments"
    assert 0 <= output["confidence"] <= 1
    assert output["version"] == "test-v1"
    assert output["request_id"] == response.headers["X-Request-ID"]


@pytest.mark.parametrize("text", ["", "  ", 42, "x" * 501, None])
def test_bad_input(client, text):
    response = client.post("/predict", json={"text": text})
    assert response.status_code == 422
    assert "request_id" in response.json()
    assert "input" not in response.json()


def test_gate(model):
    cases = [json.loads(line) for line in (ROOT / "eval/cases.jsonl").read_text(
        encoding="utf-8").splitlines()]
    policy = json.loads((ROOT / "eval/policy.json").read_text())
    report = evaluate(model, cases)
    assert gate(report, policy)["passed"]
    assert not gate({**report, "accuracy": 0.25}, policy)["passed"]
