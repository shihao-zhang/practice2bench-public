"""Compatibility module for pre-adapter callers."""

import sys

from practice2bench.harness.legacy import legacy_module

sys.modules[__name__] = legacy_module("process")
