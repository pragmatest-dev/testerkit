"""Translate :class:`SweepEntry` → pytest ``parametrize`` call shape.

The :class:`SweepEntry` model itself is runner-neutral (lives in
:mod:`testerkit.models.test_config`) — it just says "run this test body
N times with these argument bindings." Every runner has that idea.

This module is the *pytest-specific* translator: it takes a SweepEntry
and emits ``(argnames, argvalues)`` tuples shaped for
:meth:`pytest.Metafunc.parametrize`. Other runners would ship their
own translator next door (``openhtf_plugin/sweeps.py``, etc.) emitting
their own multi-run primitive.

``TestEntry.sweeps`` — typed :class:`SweepEntry` instances from a sequence step or a
profile's ``steps:`` entry — feeds sweep data through here.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import pytest

from testerkit.models.test_config import SweepEntry, TestEntry

# The class of what ``pytest.param`` returns; pytest has no public name for it.
_PARAM_TYPE = type(pytest.param())


def _sweep_values(values: list[Any]) -> list[Any]:
    """A sweep's values, each ``{value, id, marks}`` entry as a ``pytest.param``."""
    out: list[Any] = []
    for entry in values:
        if isinstance(entry, dict) and "value" in entry:
            marks = [getattr(pytest.mark, name) for name in entry.get("marks") or []]
            entry = pytest.param(entry["value"], id=entry.get("id"), marks=marks)
        out.append(entry)
    return out


def sweep_to_parametrize_args(entry: SweepEntry) -> tuple[str, list[Any]]:
    """Translate one :class:`SweepEntry` into ``(argnames, argvalues)``.

    Single-key dict = one independent sweep. Multi-key dict = a zipped
    sweep (paired argvalues, single nesting level). Zip-dim coherence
    is already validated by Pydantic (see :class:`SweepEntry`'s
    after-validator); this is purely a structural translation into
    the ``argnames, argvalues`` shape pytest's ``metafunc.parametrize``
    expects (and other runners adapt to their own parametrize call).
    """
    group = entry.root
    argnames = list(group.keys())
    argvalues_lists = list(group.values())
    if len(argnames) == 1:
        return argnames[0], _sweep_values(argvalues_lists[0])
    argname_str = ",".join(argnames)
    argvalues = [list(t) for t in zip(*argvalues_lists, strict=True)]
    return argname_str, argvalues


def parametrize_calls_for_entry(
    entry: TestEntry,
) -> list[tuple[Any, list[Any], dict[str, Any]]]:
    """Yield all ``(argnames, argvalues, extra)`` triples a TestEntry implies.

    ``entry.sweeps`` translated via :func:`sweep_to_parametrize_args`, in declared order.
    """
    out: list[tuple[Any, list[Any], dict[str, Any]]] = []
    for sweep in entry.sweeps:
        argnames, argvalues = sweep_to_parametrize_args(sweep)
        out.append((argnames, argvalues, {}))
    return out


def parametrize_argnames(argnames: Any) -> list[str]:
    """The names of a parametrize call's ``argnames`` (``"a,b"`` or a list)."""
    if isinstance(argnames, str):
        return [name.strip() for name in argnames.split(",") if name.strip()]
    return list(argnames)


def parametrize_row(argnames: Any, raw: Any) -> Any:
    """The values of one entry of ``argvalues``, one for each name, as pytest reads it."""
    if isinstance(raw, _PARAM_TYPE):  # pytest.param(...)
        return raw.values
    # One name in a text takes the whole entry, unless the text ends with a comma.
    if isinstance(argnames, str) and "," not in argnames:
        return (raw,)
    return raw


def join_rows(first: dict[str, Any], second: dict[str, Any]) -> dict[str, Any]:
    """One row of two crossed rows: the values of both, and the marks on the values of both."""
    row = {**first, **second}
    marks = (*first.get("_marks", ()), *second.get("_marks", ()))
    if marks:
        row["_marks"] = marks
    ids = {**first.get("_ids", {}), **second.get("_ids", {})}
    if ids:
        row["_ids"] = ids
    return row


def parametrize_call_rows(argnames: Any, argvalues: list[Any]) -> list[dict[str, Any]]:
    """Convert one parametrize call into a list of row dicts.

    Used to cross-product multiple parametrize calls when the runner
    needs to materialize the full Cartesian matrix (e.g. pytest's
    self-loop ``vectors`` fixture). The marks of a ``pytest.param`` are under ``_marks``;
    its ``id`` under ``_ids``.
    """
    names = parametrize_argnames(argnames)
    rows: list[dict[str, Any]] = []
    for raw in argvalues:
        values = parametrize_row(argnames, raw)
        if not isinstance(values, (tuple, list)):
            raise ValueError(f"parametrize {argnames!r} expected a tuple per row; got {values!r}")
        row = dict(zip(names, values, strict=True))
        if isinstance(raw, _PARAM_TYPE):
            if raw.marks:
                row["_marks"] = tuple(getattr(mark, "mark", mark) for mark in raw.marks)
            if raw.id and len(names) == 1:
                row["_ids"] = {names[0]: raw.id}
        rows.append(row)
    return rows


def marked_rows(entries: Sequence[SweepEntry]) -> list[dict[str, Any]]:
    """The rows of resolved sweep layers, as `sweep_rows` orders them, with the marks and
    ids of their `{value, id, marks}` entries under `_marks` and `_ids`."""
    rows: list[dict[str, Any]] = [{}]
    for entry in entries:
        layer = parametrize_call_rows(*sweep_to_parametrize_args(entry))
        rows = [join_rows(first, second) for first in rows for second in layer]
    return rows


def plain_row(row: Mapping[str, Any]) -> dict[str, Any]:
    """The values of a row, without its marks and ids."""
    return {name: value for name, value in row.items() if name not in ("_marks", "_ids")}
