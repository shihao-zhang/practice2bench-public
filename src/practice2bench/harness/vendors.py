"""Map model identities to their creators independently of routing and harness names."""

from __future__ import annotations

import os
import re
from collections.abc import Sequence
from pathlib import Path

import yaml

UNPINNED = "unpinned"
_RULES = {
    "openai": r"(?:gpt-.+|chatgpt-.+|o[134](?:-.+)?)",
    "anthropic": r"claude[- ].+",
    "google": r"(?:(?:gemini|gemma)[- ].+|orchestrator \(carbon\))",
    "deepseek": r"deepseek[- ].+",
    "mistral": r"(?:mistral|mixtral|codestral)[- ].+",
    "meta": r"llama[- ].+",
    "alibaba": r"qwen[-0-9].*",
    "xai": r"grok[- ].+",
    "moonshot": r"kimi[- ].+",
}


def _known(model: str) -> str | None:
    base = model.strip().lower().rsplit("/", 1)[-1].split(":")[0]
    return next(
        (v for v, pattern in _RULES.items() if re.fullmatch(pattern, base)), None
    )


def model_vendor(model: str | None) -> str | None:
    if not model or model.strip().lower() in {UNPINNED, "auto", "default", "unknown"}:
        return None
    known = _known(model)
    if known:
        return known
    path = Path(os.environ.get("P2B_HOME", Path.home() / ".p2b")) / "vendors.yaml"
    if not path.exists():
        return None
    mapping = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(mapping, dict) or not all(
        isinstance(k, str)
        and isinstance(v, str)
        and re.fullmatch("[a-z][a-z0-9_-]*", v.lower())
        for k, v in mapping.items()
    ):
        raise ValueError(
            "vendors.yaml needs a mapping from exact model IDs to vendor IDs"
        )
    value = {k.casefold(): v.casefold() for k, v in mapping.items()}.get(
        model.casefold()
    )
    return str(value) if value and value not in {"unknown", UNPINNED} else None


def vendor_gate(judge_model: str | None, models: Sequence[str | None]) -> str | None:
    vendor = model_vendor(judge_model)
    subjects = {model_vendor(m) for m in models}
    if vendor is not None and vendor in subjects:
        return "judge_vendor_conflict"
    if vendor is None or None in subjects or not subjects:
        return "judge_vendor_unknown"
    return None
