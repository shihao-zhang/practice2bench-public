#!/bin/sh
set -eu
mkdir -p /logs/verifier
p2b verify "${P2B_TASK_DIR:-/tests/task}" "${P2B_ARTIFACT_DIR:-/app/artifacts}" --judge "${P2B_JUDGE:-fake}" --json > /logs/verifier/verdict.json
python - <<'PY'
import json
from pathlib import Path
logs = Path('/logs/verifier')
verdict = json.loads((logs / 'verdict.json').read_text())
if verdict['outcome'] not in ('pass', 'valid_fail'):
    raise SystemExit(f"Verifier could not score this run: {verdict['outcome']}")
(logs / 'reward.txt').write_text('1' if verdict['outcome'] == 'pass' else '0')
PY
