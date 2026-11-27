"""Shared pytester helper: write the project's only profile, which bare ``pytest`` selects."""

from __future__ import annotations

import textwrap

import pytest


def write_default_profile(pytester: pytest.Pytester, text: str) -> None:
    """Write ``profiles/p.yaml`` (the ``tests:`` / ``limits:`` shape) and make it the default."""
    (pytester.path / "testerkit.yaml").write_text("name: demo\ndefault_profile: p\n")
    (pytester.path / "profiles").mkdir(exist_ok=True)
    (pytester.path / "profiles" / "p.yaml").write_text(textwrap.dedent(text))
