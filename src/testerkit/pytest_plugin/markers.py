"""Pytest marker translation for TesterKit :class:`TestEntry` fields.

The cascade-merged :class:`TestEntry` carries every TesterKit-marker
field as a typed Pydantic value. This module turns those fields into
``pytest.mark.testerkit_<name>(...)`` calls and attaches them to the
test item, plus translates the ``marks`` entries (``flaky`` / ``timeout`` /
etc.) a step or profile wrote in YAML.

Also lives here:

* :func:`normalize_inline_list_payload` — accept either varargs or a
  single list arg from inline marker decorators; produce a canonical
  list of entries.
* :func:`enforce_no_inline_stacking` — raise a clear error when more
  than one ``testerkit_X`` marker of the same name decorates a test.
* :func:`extract_characteristic_marker_ids` — pull the list of
  characteristic IDs out of a ``testerkit_characteristics`` marker payload.
"""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import BaseModel

from testerkit.models.test_config import MeasurementLimitConfig, MockEntry, TestEntry

TESTERKIT_MARKER_NAMES: tuple[str, ...] = (
    "testerkit_limits",
    "testerkit_sweeps",
    "testerkit_mocks",
    "testerkit_characteristics",
    "testerkit_connections",
    "testerkit_retry",
    "testerkit_prompts",
    "testerkit_auto_answers",
)
"""Names of the TesterKit markers that map 1:1 to ``TestEntry`` fields.

Used to enforce the no-stacking rule on inline decorators — at most
one of each per function — and to filter cascade-injected vs. inline
sources.
"""


class StackedMarkersError(ValueError):
    """Raised when a function carries more than one inline ``testerkit_X`` marker.

    Multi-sweep goes in the single payload list; ``parametrize`` is
    the explicit exception (it's not in :data:`TESTERKIT_MARKER_NAMES`,
    so pytest's native stacking convention stays for it).
    """


def apply_entry_markers(item: pytest.Item, entry: TestEntry) -> None:
    """Attach pytest markers for every non-empty TesterKit field on ``entry``.

    Emits one ``testerkit_<name>`` marker per field, then walks ``entry.marks`` for
    ecosystem marks (``flaky`` / ``timeout`` / etc.).
    """
    if entry.limits:
        item.add_marker(pytest.mark.testerkit_limits(**dict(entry.limits)))
    if entry.sweeps:
        item.add_marker(pytest.mark.testerkit_sweeps([s.root for s in entry.sweeps]))
    if entry.mocks:
        item.add_marker(pytest.mark.testerkit_mocks(list(entry.mocks)))
    # retry / connections / characteristics are read first-marker-wins, so config
    # markers go in front of the test's own decorators (append=False). limits /
    # prompts / mocks are read last-wins and keep appending.
    if entry.characteristics:
        item.add_marker(
            pytest.mark.testerkit_characteristics(list(entry.characteristics)), append=False
        )
    if entry.connections:
        # ``entry.connections`` is the discriminated one-of: list[str]
        # binds by fixture-connection name (passed positionally to the
        # marker, matching ``testerkit_characteristics([...])`` shape);
        # dict[str, Any] binds by instrument → channel (passed as
        # kwargs, matching ``testerkit_limits(**by_name)`` shape).
        if isinstance(entry.connections, list):
            item.add_marker(pytest.mark.testerkit_connections(entry.connections), append=False)
        else:
            item.add_marker(pytest.mark.testerkit_connections(**entry.connections), append=False)
    if entry.retry is not None:
        item.add_marker(
            pytest.mark.testerkit_retry(**entry.retry.model_dump(exclude_none=True)), append=False
        )
    if entry.prompts:
        item.add_marker(pytest.mark.testerkit_prompts(**dict(entry.prompts)))

    for marker_entry in entry.marks:
        ((name, payload),) = marker_entry.items()
        marker = getattr(pytest.mark, name)
        if isinstance(payload, dict):
            item.add_marker(marker(**payload), append=False)
        elif isinstance(payload, list):
            item.add_marker(marker(*payload), append=False)
        elif payload is None:
            item.add_marker(marker, append=False)
        else:
            item.add_marker(marker(payload), append=False)


# The markers a profile's ``steps:`` entry gives a plain test, by name, for each field it
# replaces: the test's own, its class's and its module's markers of that name no longer apply.
REPLACED_MARKS: pytest.StashKey[dict[str, list[pytest.Mark]]] = pytest.StashKey()


# The measurement names a sequence or profile states a limit (or ``null``) for on this item. The
# limit markers merge every layer; this says which names a file states, so a file's limit
# replaces the one in a ``verify`` call.
FILE_LIMITS: pytest.StashKey[frozenset[str]] = pytest.StashKey()

# The names whose limit on this item is one from the top of its sequence.
DEFAULT_LIMITS: pytest.StashKey[frozenset[str]] = pytest.StashKey()

# By name, what each file layer states for a limit of this item, the replaced ones too. A merged
# marker holds the last one only, and the units of them all count.
FILE_LAYERS: pytest.StashKey[dict[str, list[MeasurementLimitConfig | None]]] = pytest.StashKey()


def replace_code_markers(item: pytest.Item, entry: TestEntry, fields: list[str]) -> None:
    """Apply *entry* to *item*, its *fields* replacing what the code gives for them."""
    names = [f"testerkit_{field}" for field in fields]
    item.own_markers[:] = [m for m in item.own_markers if m.name not in names]
    apply_entry_markers(item, entry)
    if names:
        item.stash[REPLACED_MARKS] = {
            name: [m for m in item.own_markers if m.name == name] for name in names
        }


def field_markers(node: Any, name: str) -> list[pytest.Mark]:
    """The ``testerkit_<field>`` markers that apply to *node*, closest first."""
    replaced = node.stash.get(REPLACED_MARKS, {})
    return replaced[name] if name in replaced else list(node.iter_markers(name))


def mock_entries(marker: Any) -> list[MockEntry]:
    """The typed entries a ``testerkit_mocks`` marker carries.

    Raises ``ValueError`` when the payload is not a list of entries or an entry is not valid.
    """
    return [
        raw if isinstance(raw, MockEntry) else MockEntry.model_validate(raw)
        for raw in normalize_inline_list_payload(
            "testerkit_mocks", marker.args, dict(marker.kwargs)
        )
    ]


def normalize_inline_list_payload(
    name: str, args: tuple[Any, ...], kwargs: dict[str, Any]
) -> list[Any]:
    """Normalize varargs-of-entries or single-list-arg into a canonical list.

    Used by inline ``@pytest.mark.testerkit_sweeps`` / ``testerkit_mocks`` /
    ``testerkit_characteristics`` payload extraction. Sequence / profile cascade
    produces the canonical list shape directly via Pydantic; inline
    accepts either a single list or pytest-style varargs (parametrize
    convention) for ergonomic stacking of single-entry markers.

    Entries may be raw dicts (from inline decorators) or already-typed
    Pydantic models (when the cascade injected the marker with typed
    instances). Caller validates per-entry shape against the right
    Pydantic model.
    """

    def _entry_ok(value: Any) -> bool:
        return isinstance(value, (dict, BaseModel))

    if kwargs:
        raise ValueError(
            f"{name} does not accept keyword arguments; pass a list of "
            "entries as one positional argument or varargs."
        )
    if not args:
        raise ValueError(f"{name} requires at least one entry.")
    if len(args) == 1 and isinstance(args[0], list):
        payload = args[0]
    elif all(_entry_ok(a) for a in args):
        payload = list(args)
    else:
        raise ValueError(
            f"{name} payload must be a single list or varargs of entries; got {args!r}"
        )
    for entry in payload:
        if not _entry_ok(entry):
            raise ValueError(f"{name} entries must be dicts or models; got {entry!r}")
    return list(payload)


def enforce_no_inline_stacking(marker_names: list[str]) -> None:
    """Raise :class:`StackedMarkersError` if any ``testerkit_X`` name appears more than once.

    ``marker_names`` is the flat list of inline marker names attached
    to one test function (e.g. from pytest's ``item.own_markers``).
    Cascade-injected markers are not the caller's concern — Pydantic's
    dict-shaped ``limits:`` / ``prompts:`` and singleton ``connections:``
    / ``retry:`` enforce one-per-scope by construction; ``sweeps:`` /
    ``mocks:`` / ``specs:`` are list fields where stacking is
    intentional.
    """
    counts: dict[str, int] = {}
    for name in marker_names:
        if name in TESTERKIT_MARKER_NAMES:
            counts[name] = counts.get(name, 0) + 1
    duplicates = sorted(name for name, n in counts.items() if n > 1)
    if duplicates:
        raise StackedMarkersError(
            f"stacked TesterKit markers not allowed: {duplicates}. "
            "Consolidate into one marker per type — multi-entry payloads (list of "
            "dicts for sweeps/mocks, multiple kwargs for limits/prompts) are "
            "supported on a single marker."
        )


def extract_characteristic_marker_ids(payloads: list[Any]) -> list[str]:
    """Extract characteristic IDs from a ``testerkit_characteristics`` marker's payloads.

    ``payloads`` is a list of marker payloads; in practice it always
    has exactly one entry because :func:`enforce_no_inline_stacking`
    rejects multiple ``testerkit_characteristics`` markers on the same
    test. The caller still passes a list for symmetry with the other
    marker extractors. Inline decorators may pass either varargs of
    strings or a single list arg; sequence / profile cascade always
    passes a single list. Returns ``[]`` if no payload is present
    (marker absent / empty).
    """
    if not payloads:
        return []
    payload = payloads[0]

    payload_args: tuple[Any, ...] = payload if isinstance(payload, tuple) else (payload,)

    if not payload_args:
        raise ValueError("testerkit_characteristics requires at least one characteristic ID.")
    if len(payload_args) == 1 and isinstance(payload_args[0], list):
        ids = payload_args[0]
    elif all(isinstance(a, str) for a in payload_args):
        ids = list(payload_args)
    else:
        raise ValueError(
            f"testerkit_characteristics payload must be a list of characteristic ID strings "
            f"(or varargs of strings); got {payload_args!r}"
        )
    if not all(isinstance(i, str) for i in ids):
        raise ValueError(f"testerkit_characteristics entries must be strings; got {ids!r}")
    return list(ids)
