"""The names that events saved by an earlier release use, and how they are read now (Y272).

The event files on disk stay as they were written. Each reader of them calls
:func:`upgrade_event` (one event) or :func:`upgrade_event_table` (one file's rows), so that
everything above the files sees the current names only. A request that names an old event type
is refused with the current one, and one for a type that does not exist is refused too
(:func:`check_event_type`). Reading a file that holds such a type is not refused.
"""

from __future__ import annotations

import json
from typing import Any

import pyarrow as pa

from testerkit.config_errors import ConfigError, did_you_mean
from testerkit.data.events import ALL_EVENTS, EVENT_CATALOG_VERSION, EVENT_CATALOG_VERSION_KEY
from testerkit.data.schema_dispatch import register_adapter
from testerkit.data.schema_versions import CURRENT_SCHEMA_VERSION, SchemaStore

# Old event type to the current one (Y274).
EVENT_TYPES: dict[str, str] = {
    "dialog.opened": "prompt.opened",
    "dialog.answer_offered": "prompt.answer_offered",
    "dialog.responded": "prompt.answered",
}

_KNOWN_TYPES = frozenset(cls.model_fields["event_type"].default for cls in ALL_EVENTS)

# A column only the event files of an earlier release have.
_OLD_FILE_COLUMN = "dialog_id"
_OLD_COLUMNS = {"dialog_id": "prompt_id", "dialog_type": "prompt_type"}


# The saved source of an auto answer (Y275): a value of ``source_method``, alone or by name.
_OLD_SOURCE = "stand_in"
_NEW_SOURCE = "auto_answer"
_SOURCES_BY_NAME = ("input_source_methods", "output_source_methods")


def upgrade_event(data: dict[str, Any]) -> dict[str, Any]:
    """*data*, one saved event, with the current names. Changed in place and returned."""
    _upgrade_sources(data)
    old_type = data.get("event_type")
    if old_type not in EVENT_TYPES:
        return data
    data["event_type"] = EVENT_TYPES[old_type]
    if "dialog_id" in data:
        data["prompt_id"] = data.pop("dialog_id")
    if "dialog_type" in data:
        kind = data.pop("dialog_type")
        if kind == "input":
            # Text and number were one type. Without ``input_type`` the type is not known.
            input_type = data.get("input_type")
            kind = input_type if input_type in ("text", "number") else None
        data["prompt_type"] = kind
    # A run ended from a prompt was "cancelled" (Y276).
    if data.get("response_type") == "cancelled":
        data["response_type"] = "stopped"
    if isinstance(answer := data.get("answer"), dict) and "cancelled" in answer:
        answer["stopped"] = answer.pop("cancelled")
    return data


def _upgrade_sources(data: dict[str, Any]) -> None:
    if data.get("source_method") == _OLD_SOURCE:
        data["source_method"] = _NEW_SOURCE
    for key in _SOURCES_BY_NAME:
        if sources := data.get(key):
            data[key] = {
                name: _NEW_SOURCE if source == _OLD_SOURCE else source
                for name, source in sources.items()
            }


def upgrade_event_table(table: pa.Table) -> pa.Table:
    """The rows of one event file with the current names, in the columns and in the JSON.

    A file written by this release is returned as it is.
    """
    if _OLD_FILE_COLUMN not in table.column_names:
        return table
    types = table.column("event_type").to_pylist()
    payloads = table.column("json").to_pylist()
    prompt_types: list[str | None] = [None] * table.num_rows
    response_types: list[str | None] = [None] * table.num_rows
    for row, event_type in enumerate(types):
        if event_type not in EVENT_TYPES and f'"{_OLD_SOURCE}"' not in payloads[row]:
            continue
        data = upgrade_event(json.loads(payloads[row]))
        types[row] = data["event_type"]
        payloads[row] = json.dumps(data, separators=(",", ":"))
        prompt_types[row] = data.get("prompt_type")
        response_types[row] = data.get("response_type")
    for name, values in (("event_type", types), ("json", payloads)):
        index = table.column_names.index(name)
        table = table.set_column(index, name, pa.array(values, table.schema.field(name).type))
    table = table.rename_columns([_OLD_COLUMNS.get(name, name) for name in table.column_names])
    for name, values in (("prompt_type", prompt_types), ("response_type", response_types)):
        if name not in table.column_names:
            continue
        index = table.column_names.index(name)
        table = table.set_column(index, name, pa.array(values, pa.string()))
    # Stamped as what it is now: a server that does not know these names refuses the rows, and
    # they are sent again once it does.
    return table.replace_schema_metadata(
        {
            b"schema_version": CURRENT_SCHEMA_VERSION[SchemaStore.EVENTS_ENVELOPE].encode(),
            EVENT_CATALOG_VERSION_KEY: EVENT_CATALOG_VERSION.encode(),
        }
    )


def _as_saved(table: pa.Table) -> pa.Table:
    return table


# Event files of 0.7.0 on are of epoch 0.2. The rename is one adapter, on the envelope; the
# payload catalog of the same files needs nothing more.
register_adapter(SchemaStore.EVENTS_ENVELOPE, "0.2", upgrade_event_table)
register_adapter(SchemaStore.EVENT_CATALOG, "0.2", _as_saved)


_NEVER_WRITTEN = "it was removed in 0.8.0 because nothing wrote it"
# Types that no release ever wrote, and what to do about a filter that asks for one.
_REMOVED_TYPES = {
    "diagnostic.warning": "use 'warning.raised'",
    "fixture.calibration_warning": "use 'warning.raised'",
    "diagnostic.error": _NEVER_WRITTEN,
    "fixture.uut_scanned": _NEVER_WRITTEN,
}


def check_event_type(event_type: str | None) -> None:
    """Refuse to filter by a type that no event has, or by an old name.

    Raises:
        ConfigError: *event_type* is an old name, or no event type.
    """
    if event_type in EVENT_TYPES:
        new = EVENT_TYPES[event_type]
        raise ConfigError(
            field="event_type",
            problem=f"the event {event_type!r} is now {new!r}",
            fix=f"ask for {new!r}",
        )
    if event_type in _REMOVED_TYPES:
        raise ConfigError(
            field="event_type",
            problem=f"there is no event type {event_type!r}",
            fix=_REMOVED_TYPES[event_type],
        )
    if event_type and event_type not in _KNOWN_TYPES:
        near = did_you_mean(event_type, sorted(_KNOWN_TYPES))
        raise ConfigError(
            field="event_type",
            problem=f"there is no event type {event_type!r}",
            fix=f"did you mean {near!r}?" if near else "use a type from the Events reference",
        )
