import os
import subprocess
import sys
import time

import pytest

from practice2bench.workspace.process import run_tree


def test_timeout_stops_descendants(tmp_path):
    child = (
        "import pathlib,time; pathlib.Path('started').touch(); "
        "time.sleep(6); pathlib.Path('late').touch()"
    )
    parent = f"import sys,subprocess; subprocess.run([sys.executable,'-c',{child!r}])"
    with pytest.raises(subprocess.TimeoutExpired):
        run_tree(
            [sys.executable, "-c", parent],
            input=b"start",
            cwd=tmp_path,
            env=dict(os.environ),
            timeout=4,
        )
    assert (tmp_path / "started").exists()
    time.sleep(3)
    assert not (tmp_path / "late").exists()
