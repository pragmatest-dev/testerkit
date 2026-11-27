"""The pytest-flags table of the generated reference skips hidden options."""

from __future__ import annotations

import ast
import importlib.util
from pathlib import Path

_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "generate_reference_docs.py"
_SPEC = importlib.util.spec_from_file_location("generate_reference_docs", _SCRIPT)
assert _SPEC is not None and _SPEC.loader is not None
_MODULE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MODULE)

_SOURCE = """
import argparse

def pytest_addoption(group):
    group.addoption("--shown", default=None, help="A visible option")
    group.addoption("--hidden", default=None, help=argparse.SUPPRESS)
"""


def test_a_suppressed_option_is_not_listed() -> None:
    func = ast.parse(_SOURCE).body[1]
    assert isinstance(func, ast.FunctionDef)

    flags = [entry["flag"] for entry in _MODULE._extract_addoption_calls(func)]

    assert flags == ["--shown"]
