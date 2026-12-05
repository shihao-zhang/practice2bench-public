"""Download verified weights on the runner and start three independent model processes."""

import hashlib
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

IMAGE = "ghcr.io/ggml-org/llama.cpp@sha256:274fd90110965ee3c3bf519894745d139eb537c2ea045225c86a9fec8601a21c"
MODELS = json.loads(Path(__file__).with_name("three_models.json").read_bytes())


def acquire(entry):
    url = f"https://huggingface.co/{entry['repo']}/resolve/{entry['revision']}/{entry['file']}"
    target = folder / entry["file"]
    subprocess.run(
        ["curl", "-fLsS", "--retry", "3", url, "-o", str(target)], check=True
    )
    with target.open("rb") as source:
        checksum = hashlib.file_digest(source, "sha256").hexdigest()
    if checksum != entry["sha256"]:
        raise ValueError(f"Unexpected weight digest for {url}")
    print(f"{entry['role']} {url} {checksum}", flush=True)


def serve(entry):
    properties = (
        {
            "status": {"type": "string", "enum": ["met", "unmet", "undecidable"]},
            "reason": {"type": "string", "minLength": 1},
        }
        if entry["role"] == "judge"
        else {"document": {"type": "string"}}
    )
    schema = {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }
    fname = entry["file"]
    subprocess.run(
        [
            "docker",
            "run",
            "-d",
            "--name",
            "inference-" + entry["role"],
            "--network",
            "none" if entry["role"] == "A" else "container:inference-A",
            "--mount",
            f"type=bind,src={folder / fname},dst=/model.gguf,readonly",
            IMAGE,
            "-m",
            "/model.gguf",
            "--alias",
            entry["model"],
            "--port",
            str(entry["port"]),
            "--host",
            "127.0.0.1",
            "--temp",
            "0",
            "--jinja",
            "--reasoning",
            "off",
            "-t",
            "4",
            "-np",
            "1",
            "-c",
            str(entry["ctx"]),
            "--json-schema",
            json.dumps(schema),
        ],
        check=True,
    )


if __name__ == "__main__":
    folder = Path(sys.argv[1]).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(3) as workers:
        list(workers.map(acquire, MODELS))
    for entry in MODELS:
        serve(entry)
