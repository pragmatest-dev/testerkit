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

from typing import Any

from testerkit.models.test_config import SweepEntry, TestEntry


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
        return argnames[0], list(argvalues_lists[0])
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
        return [name.strip() for name in argnames.split(",")]
    return list(argnames)


def parametrize_call_rows(argnames: Any, argvalues: list[Any]) -> list[dict[str, Any]]:
    """Convert one parametrize call into a list of row dicts.

    Used to cross-product multiple parametrize calls when the runner
    needs to materialize the full Cartesian matrix (e.g. pytest's
    self-loop ``vectors`` fixture). Skips per-case ``id`` / ``marks``.
    """
    names = parametrize_argnames(argnames)
    rows: list[dict[str, Any]] = []
    for raw in argvalues:
        values = getattr(raw, "values", None)
        if values is None:
            values = raw
        if len(names) == 1:
            rows.append({names[0]: values})
        else:
            if not isinstance(values, (tuple, list)):
                raise ValueError(
                    f"parametrize {argnames!r} expected a tuple per row; got {values!r}"
                )
            rows.append(dict(zip(names, values, strict=True)))
    return rows
