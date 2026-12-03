"""Shared pytester helper: write the project's only profile, which bare ``pytest`` selects.

The tests that use it were written against the old profile shape (root-level marker
fields apply to every test; ``tests:`` carries per-class / per-test overrides).
A profile now has only ``steps:`` keyed by test name, so the helper translates the old
shape: it reads the test files already in the pytester directory, and gives every
test the root fields, its class's fields and its own entry, merged last-wins.
"""

from __future__ import annotations

import ast
import textwrap
from pathlib import Path
from typing import Any

import pytest
import yaml

_KEYED = ("limits", "prompts")
_PROFILE_KEYS = ("fixture", "stations", "mock_instruments", "auto_confirm", "test_phase")


def _merge(into: dict[str, Any], entry: dict[str, Any]) -> None:
    for key, value in entry.items():
        if key == "runner":
            for marker in value.get("markers", []):
                ((name, payload),) = marker.items()
                if name == "parametrize":
                    # ``parametrize: [name, [values]]`` is a sweep layer.
                    into["sweeps"] = [*into.get("sweeps", []), {payload[0]: payload[1]}]
                else:
                    into["marks"] = [*into.get("marks", []), marker]
            continue
        if key in ("tests", "description"):
            continue
        if key in _KEYED:
            into[key] = {**into.get(key, {}), **value}
        elif key in ("sweeps", "mocks") and key in into:
            into[key] = [*into[key], *value]
        else:
            into[key] = value


def _tests_in(directory: Path) -> list[tuple[str | None, str]]:
    found: list[tuple[str | None, str]] = []
    for path in sorted(directory.rglob("test_*.py")):
        for node in ast.parse(path.read_text()).body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test"):
                found.append((None, node.name))
            elif isinstance(node, ast.ClassDef):
                found.extend(
                    (node.name, item.name)
                    for item in node.body
                    if isinstance(item, ast.FunctionDef) and item.name.startswith("test")
                )
    return found


def translate_profile(text: str, directory: Path) -> str:
    """The new-shape profile (``steps:``) equivalent to the old-shape *text*."""
    old = yaml.safe_load(textwrap.dedent(text)) or {}
    own = {k: v for k, v in old.items() if k in _PROFILE_KEYS}
    top = {k: v for k, v in old.items() if k not in ("tests", *_PROFILE_KEYS)}
    tests = old.get("tests", {})
    steps: dict[str, dict[str, Any]] = {}
    for cls, func in _tests_in(directory):
        entry: dict[str, Any] = {}
        _merge(entry, top)
        class_branch = tests.get(cls, {}) if cls else {}
        if cls:
            _merge(entry, class_branch)
        for key in (func, f"{cls}.{func}" if cls else None):
            if key and key in tests:
                _merge(entry, tests[key])
        leaf = class_branch.get("tests", {}).get(func)
        if leaf:
            _merge(entry, leaf)
        if entry:
            steps[f"{cls}/{func}" if cls else func] = entry
    return yaml.safe_dump({**own, "steps": steps}, sort_keys=False)


def write_default_profile(pytester: pytest.Pytester, text: str) -> None:
    """Write ``profiles/p.yaml`` from old-shape *text* and make it the default profile."""
    (pytester.path / "testerkit.yaml").write_text("name: demo\ndefault_profile: p\n")
    (pytester.path / "profiles").mkdir(exist_ok=True)
    (pytester.path / "profiles" / "p.yaml").write_text(translate_profile(text, pytester.path))
