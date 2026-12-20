import csv
import importlib.metadata
import json
import os
import platform
import shutil
import subprocess

from app.model import SEED, build_model
from pipeline.quality import evaluate as evaluate_cases, gate
from pipeline.store import ROOT, STATE, digest, read_json, release_dir, run_dir, write_json

EXPERIMENT = "signal-desk-routing"
REGISTRY = "signal-desk-router"
INPUTS = {"train.csv": ROOT / "data/train.csv",
          "cases.jsonl": ROOT / "eval/cases.jsonl",
          "policy.json": ROOT / "eval/policy.json"}


def tracking():
    import mlflow

    STATE.mkdir(parents=True, exist_ok=True)
    if not os.environ.get("MLFLOW_TRACKING_URI"):
        mlflow.set_tracking_uri(f"sqlite:///{STATE / 'mlflow.db'}")
    if mlflow.get_experiment_by_name(EXPERIMENT) is None:
        mlflow.create_experiment(EXPERIMENT, artifact_location=(STATE / "mlartifacts").as_uri())
    mlflow.set_experiment(EXPERIMENT)


def revision():
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT,
                                       stderr=subprocess.DEVNULL, text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        return "source-archive"


def source_hash():
    sources = sorted([*ROOT.glob("app/*.py"), *ROOT.glob("pipeline/*.py"),
                      *ROOT.glob("dags/*.py"), ROOT / "requirements.txt",
                      ROOT / "requirements-runtime.txt"])
    return {str(p.relative_to(ROOT)): digest(p) for p in sources}


def prepare(key, variant):
    directory = run_dir(key)
    manifest = {
        "variant": variant,
        "git_commit": revision(),
        "source_sha256": source_hash(),
        "input_sha256": {name: digest(path) for name, path in INPUTS.items()},
        "data_version": "synthetic-1.0.0",
        "python": platform.python_version(),
        "dependencies": {name: importlib.metadata.version(name)
                         for name in ["scikit-learn", "numpy", "scipy", "joblib", "mlflow"]},
        "seed": SEED,
        "command": f"python -m pipeline run --run-key {key} --variant {variant}",
    }
    directory.mkdir(parents=True, exist_ok=True)
    if (directory / "manifest.json").exists():
        if read_json(directory / "manifest.json") != manifest:
            raise RuntimeError("Run key already exists with different inputs; use a new key")
    else:
        for name, path in INPUTS.items():
            shutil.copyfile(path, directory / name)
        write_json(directory / "manifest.json", manifest)
    print(f"prepare: {directory}")


def evaluate(key):
    import joblib
    import mlflow
    import mlflow.sklearn

    directory = run_dir(key)
    manifest = read_json(directory / "manifest.json")
    for name, sha in manifest["input_sha256"].items():
        if digest(directory / name) != sha:
            raise RuntimeError(f"Input checksum mismatch: {name}")
    if manifest["source_sha256"] != source_hash():
        raise RuntimeError("Source changed after prepare; create a new run")
    if (directory / "evaluation.json").exists():
        print(f"evaluate: reusing {key}")
        return
    with (directory / "train.csv").open(encoding="utf-8") as handle:
        training = list(csv.DictReader(handle))
    cases = [json.loads(line) for line in (directory / "cases.jsonl").read_text(
        encoding="utf-8").splitlines()]
    model = build_model(manifest["variant"])
    model.fit([row["text"] for row in training], [row["label"] for row in training])
    report = evaluate_cases(model, cases)
    report["variant"] = manifest["variant"]
    report["model_parameters"] = {name: str(value) for name, value in model.get_params().items()
                                  if isinstance(value, (str, int, float, bool, tuple, type(None)))}
    joblib.dump(model, directory / "model.joblib")
    report["model_sha256"] = digest(directory / "model.joblib")
    tracking()
    with mlflow.start_run(run_name=key) as run:
        mlflow.log_params({"variant": manifest["variant"], "seed": SEED,
                           "train_rows": len(training), **report["model_parameters"]})
        mlflow.set_tags({"git_commit": manifest["git_commit"],
                         "train_sha256": manifest["input_sha256"]["train.csv"],
                         "eval_sha256": manifest["input_sha256"]["cases.jsonl"],
                         "policy_sha256": manifest["input_sha256"]["policy.json"],
                         "preprocessing_version": manifest["variant"] + "-1",
                         "run_key": key})
        mlflow.log_metrics({name: report[name] for name in
                            ["accuracy", "macro_f1", "invalid_rejection"]})
        report["mlflow_run_id"] = run.info.run_id
        report["experiment_id"] = run.info.experiment_id
        mlflow.log_dict(report, "evaluation.json")
        mlflow.log_artifact(str(directory / "manifest.json"))
        for name in INPUTS:
            mlflow.log_artifact(str(directory / name), "inputs")
        mlflow.sklearn.log_model(model, "model", input_example=["Перевод завис"],
                                 pip_requirements=["scikit-learn==1.6.1", "numpy==1.26.4",
                                                   "scipy==1.13.1", "joblib==1.4.2"])
    write_json(directory / "evaluation.json", report)
    print(f"evaluate: accuracy={report['accuracy']:.3f}; run={report['mlflow_run_id']}")


def validate(key):
    import mlflow

    directory = run_dir(key)
    report = read_json(directory / "evaluation.json")
    policy = read_json(directory / "policy.json")
    result = gate(report, policy)
    write_json(directory / "validation.json", result)
    tracking()
    with mlflow.start_run(run_id=report["mlflow_run_id"]):
        mlflow.log_dict(result, "validation.json")
        mlflow.set_tag("quality_gate", "pass" if result["passed"] else "blocked")
    print(f"validate: {result}")
    if not result["passed"]:
        raise RuntimeError("Quality gate blocked the release")


def publish(key):
    import mlflow

    directory = run_dir(key)
    if (directory / "published.json").exists():
        print(f"publish: reusing {key}")
        return
    validate(key)
    report = read_json(directory / "evaluation.json")
    manifest = read_json(directory / "manifest.json")
    if digest(directory / "model.joblib") != report["model_sha256"]:
        raise RuntimeError("Model checksum mismatch")
    tracking()
    client = mlflow.MlflowClient()
    existing = [version for version in client.search_model_versions(f"name = '{REGISTRY}'")
                if version.run_id == report["mlflow_run_id"]]
    registered = existing[0] if existing else mlflow.register_model(
        f"runs:/{report['mlflow_run_id']}/model", REGISTRY)
    metadata = {
        "version": key,
        "variant": manifest["variant"],
        "git_commit": manifest["git_commit"],
        "mlflow_run_id": report["mlflow_run_id"],
        "registry": REGISTRY,
        "registry_version": str(registered.version),
        "accuracy": report["accuracy"],
        "model_sha256": report["model_sha256"],
        "eval_sha256": manifest["input_sha256"]["cases.jsonl"],
    }
    target = release_dir(key)
    target.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(directory / "model.joblib", target / "model.joblib")
    write_json(target / "release.json", metadata)
    write_json(STATE / "active.json", {"version": key})
    write_json(directory / "published.json", metadata)
    print(f"publish: {key}, registry version {registered.version}")


def rollback(version):
    directory = release_dir(version)
    release = read_json(directory / "release.json")
    if digest(directory / "model.joblib") != release["model_sha256"]:
        raise RuntimeError("Model checksum mismatch")
    write_json(STATE / "active.json", {"version": version})
    print(f"active release: {version}")
