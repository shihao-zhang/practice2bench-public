"""Bound native harness calls to the lifetime of a process group or Windows job."""

import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path


def _windows_job(child: subprocess.Popen[bytes]) -> Callable[[], None]:
    import ctypes
    from ctypes import wintypes

    if sys.platform != "win32":
        raise RuntimeError("Windows job requested on another OS")
    dll = ctypes.WinDLL("kernel32", use_last_error=True)
    handle = wintypes.HANDLE
    ptr = ctypes.c_void_p
    size = ctypes.c_size_t
    uint = wintypes.DWORD

    class Limits(ctypes.Structure):
        _fields_ = [
            ("process_time", ctypes.c_int64),
            ("job_time", ctypes.c_int64),
            ("flags", uint),
            ("min_work", size),
            ("max_work", size),
            ("max_processes", uint),
            ("affinity", size),
            ("priority", uint),
            ("scheduling", uint),
        ]

    class Extended(ctypes.Structure):
        _fields_ = [("base", Limits), ("io", ctypes.c_uint64 * 6), ("memory", size * 4)]

    dll.CreateJobObjectW.argtypes = [ptr, wintypes.LPCWSTR]
    dll.CreateJobObjectW.restype = handle
    dll.AssignProcessToJobObject.argtypes = [handle, handle]
    dll.SetInformationJobObject.argtypes = [handle, ctypes.c_int, ptr, uint]
    dll.CloseHandle.argtypes = [handle]
    job = dll.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())

    def close() -> None:
        dll.CloseHandle(job)

    info = Extended()
    info.base.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    try:
        if not dll.SetInformationJobObject(
            job, 9, ctypes.byref(info), ctypes.sizeof(info)
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        if not dll.AssignProcessToJobObject(job, getattr(child, "_handle", None)):
            raise ctypes.WinError(ctypes.get_last_error())
    except BaseException:
        close()
        raise
    return close


def run_tree(
    cmd: list[str], *, input: bytes, cwd: Path, env: dict[str, str], timeout: float
) -> subprocess.CompletedProcess[bytes]:
    deadline = time.monotonic() + timeout
    # On Windows a small Python launcher waits for stdin before running the
    # native command. This lets the parent assign it to the job before it forks.
    spawn = cmd
    if sys.platform == "win32":
        spawn = [
            getattr(sys, "_base_executable", sys.executable),
            "-I",
            "-S",
            str(Path(__file__).resolve()),
            *cmd,
        ]
    child = subprocess.Popen(
        spawn,
        cwd=cwd,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=os.name != "nt",
    )
    close: Callable[[], None] | None = None
    try:
        if sys.platform == "win32":
            close = _windows_job(child)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise subprocess.TimeoutExpired(cmd, timeout)
        payload = b"!" + input if sys.platform == "win32" else input
        stdout, stderr = child.communicate(input=payload, timeout=remaining)
        return subprocess.CompletedProcess(cmd, child.returncode, stdout, stderr)
    finally:
        if sys.platform == "win32":
            if close:
                close()
            elif child.poll() is None:
                child.kill()
        else:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        if child.returncode is None:
            child.communicate(timeout=10)


if __name__ == "__main__":
    payload = sys.stdin.buffer.read()
    if not payload.startswith(b"!"):
        raise SystemExit("Missing launch input")
    raise SystemExit(
        subprocess.run(sys.argv[1:], input=payload[1:], check=False).returncode
    )
