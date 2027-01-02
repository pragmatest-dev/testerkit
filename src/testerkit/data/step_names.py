"""How a step is named where tests of one name in different files meet.

A test of a run without a sequence is identified by its name and its file, both of which its
``step_target`` (``tests/test_a.py::TestRail::test_voltage``) holds. The step is still called
``test_voltage``; a list adds the file only where two of its rows would otherwise read the same.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any


def target_file(step_target: str | None) -> str:
    """The file of a test's ``step_target``; "" for a target that names no file."""
    return step_target.split("::", 1)[0] if step_target and "::" in step_target else ""


def with_file_buckets(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Failure pareto rows (``bucket``, ``step_target``) with the file added to the buckets that
    two files share."""
    names = with_files([(str(row["bucket"]), row.get("step_target")) for row in rows])
    return [{**row, "bucket": name} for row, name in zip(rows, names, strict=True)]


def with_files(steps: Sequence[tuple[str, str | None]]) -> list[str]:
    """One name per ``(name, step_target)`` of a list: the name, with ``(file)`` added where
    the list holds that name from more than one file."""
    files: dict[str, set[str]] = {}
    for name, target in steps:
        files.setdefault(name, set()).add(target_file(target))
    return [
        f"{name} ({target_file(target)})" if len(files[name]) > 1 and target_file(target) else name
        for name, target in steps
    ]


def retry_words(step_retry: int | None, vector_retry: int | None) -> str:
    """``vector retry 1`` or ``step retry 1``; empty for a first attempt. A rerun of the step
    counts as an attempt of its vectors too, so the two are never added: the vector's number
    is the one that applies."""
    if vector_retry:
        return f"vector retry {vector_retry}"
    return f"step retry {step_retry}" if step_retry else ""
