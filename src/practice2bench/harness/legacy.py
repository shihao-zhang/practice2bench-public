"""Resolve only explicitly requested v0.1 command and Python aliases."""

import importlib
from types import ModuleType

from .codex import adapter as original_adapter

__all__ = ["legacy_module", "original_adapter"]


def legacy_module(component: str) -> ModuleType:
    return importlib.import_module(f"{type(original_adapter).__module__}.{component}")
