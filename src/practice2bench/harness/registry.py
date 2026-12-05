"""Discover built-in adapters, never fall back to a different harness."""

from __future__ import annotations

import importlib
import pkgutil
from dataclasses import asdict
from functools import cache
from typing import Any

from .base import CapabilityUnavailable, DocumentHarness, Harness, TraceImporter


@cache
def adapters() -> dict[str, Harness]:
    package = importlib.import_module(__package__)
    result: dict[str, Harness] = {}
    for child in pkgutil.iter_modules(package.__path__):
        if child.ispkg and not child.name.startswith("_"):
            module = importlib.import_module(f"{package.__name__}.{child.name}")
            if hasattr(module, "adapter"):
                item = module.adapter
                if item.name in result:
                    raise ValueError(f"Duplicate harness {item.name}")
                result[item.name] = item
    return result


def get_harness(name: str) -> Harness:
    if name not in adapters():
        raise CapabilityUnavailable(f"Unknown harness {name}")
    return adapters()[name]


def inventory() -> dict[str, Any]:
    rows = []
    for name, adapter in sorted(adapters().items()):
        error = None
        try:
            version = adapter.identify()
            sandbox = asdict(adapter.sandbox_capability())
        except (OSError, ValueError, RuntimeError) as exc:
            version = None
            sandbox = None
            error = str(exc)
        rows.append(
            {
                "name": name,
                "installed": version is not None,
                "version": version,
                "capabilities": {
                    "import_trace": isinstance(adapter, TraceImporter),
                    "snapshot": callable(getattr(adapter, "snapshot", None)),
                    "restore": callable(getattr(adapter, "restore", None)),
                    "run": isinstance(adapter, DocumentHarness),
                    "sandbox": sandbox,
                },
                "error": error,
            }
        )
    return {"harnesses": rows}
