import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE = Path(os.getenv("SIGNAL_STATE", str(ROOT / ".state"))).resolve()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                                     dir=path.parent, delete=False) as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
        temp = handle.name
    os.replace(temp, path)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def safe_id(value):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", value):
        raise ValueError("Invalid run/release ID")
    return value


def run_dir(key):
    return STATE / "runs" / safe_id(key)


def release_dir(version):
    return STATE / "releases" / safe_id(version)


def load_release():
    override = os.getenv("SIGNAL_RELEASE")
    version = override or read_json(STATE / "active.json")["version"]
    directory = release_dir(version)
    metadata = read_json(directory / "release.json")
    if digest(directory / "model.joblib") != metadata["model_sha256"]:
        raise RuntimeError("Published model checksum mismatch")
    return directory, metadata
