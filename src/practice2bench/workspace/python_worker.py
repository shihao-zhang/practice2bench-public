"""Optional Python script execution inside a pre-provisioned Docker image."""

import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class PythonWorker:
    executable: str
    image: str
    name: str
    endpoint: str

    def encode(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def configure(cls) -> "PythonWorker | None":
        image = os.environ.get("P2B_PYTHON_IMAGE")
        if not image:
            return None
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", image):
            raise ValueError(
                "Set P2B_PYTHON_IMAGE to a locally provisioned Docker image ID (sha256:...)"
            )
        executable = shutil.which("docker")
        if not executable:
            raise ValueError("Docker CLI required for the requested Python worker")
        endpoint = os.environ.get("DOCKER_HOST") or (
            "npipe:////./pipe/docker_engine"
            if sys.platform == "win32"
            else "unix:///var/run/docker.sock"
        )
        if not endpoint.startswith(("unix:///", "npipe:////./pipe/")):
            raise ValueError("The Python worker requires a local Docker socket")
        return cls(
            str(Path(executable).resolve()), image, "p2b-" + uuid.uuid4().hex, endpoint
        )

    def remove(self) -> None:
        proc = subprocess.run(
            [self.executable, "--host", self.endpoint, "rm", "-f", self.name],
            timeout=15,
            capture_output=True,
            check=False,
        )
        if proc.returncode and b"no such container" not in proc.stderr.lower():
            raise RuntimeError("python_worker_cleanup_failed")

    def execute(self, root: Path, name: str, deadline: float) -> str:
        def docker(*args: str) -> bytes:
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError("Python worker timeout")
            try:
                process = subprocess.run(
                    [self.executable, "--host", self.endpoint, *args],
                    capture_output=True,
                    timeout=left,
                    check=False,
                )
            except subprocess.TimeoutExpired as exc:
                raise TimeoutError("Python worker timeout") from exc
            if process.returncode:
                error = process.stderr.decode(errors="replace")[:450]
                raise RuntimeError("python_worker_unavailable") from RuntimeError(error)
            return process.stdout

        # Polling CLI timeouts alone cannot stop the separate engine process.
        # A bounded in-container alarm is also installed before running the script.
        seconds = max(1, int(deadline - time.monotonic()))
        runner = (
            "import runpy,signal,sys; "
            "signal.alarm(int(sys.argv[1])); "
            "runpy.run_path(sys.argv[2],run_name='__main__')"
        )
        if any(c in str(root) for c in ',\n\r"'):
            raise ValueError("Unsupported Docker mount path")
        user = "65534:65534"
        if sys.platform != "win32":
            user = f"{os.getuid()}:{os.getgid()}"
        try:
            docker(
                "run",
                "-d",
                "--name",
                self.name,
                "--pull=never",
                "--network=none",
                "--cap-drop=ALL",
                "--user",
                user,
                "--security-opt=no-new-privileges",
                "--read-only",
                "--memory=128m",
                "--cpus=1",
                "--pids-limit=32",
                "--log-driver=local",
                "--log-opt=max-size=1m",
                "--log-opt=max-file=1",
                "--log-opt=compress=false",
                "--tmpfs=/tmp:rw,noexec,nosuid,size=16777216",
                "--mount",
                f"type=bind,src={root},dst=/work,readonly",
                "--workdir=/work",
                "--entrypoint=python",
                self.image,
                "-I",
                "-B",
                "-c",
                runner,
                str(seconds),
                "/work/" + name,
            )
            code = docker("wait", self.name).strip()
            out = docker("logs", self.name)
            if code != b"0":
                raise ValueError(
                    "Python script failed with exit code "
                    + code.decode("ascii", errors="replace")
                )
            if len(out) > 1_000_000:
                raise ValueError("Python result too large")
            return out.decode()
        finally:
            self.remove()
