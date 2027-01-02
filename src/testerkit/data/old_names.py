"""The names that events saved by an earlier release use, and how they are read now (Y272).

The event files on disk stay as they were written. Each reader of them calls
:func:`upgrade_event` (one event) or :func:`upgrade_event_table` (one file's rows), so that
everything above the files sees the current names only. A request that names an old event type
is refused with the current one, and one for a type that does not exist is refused too
(:func:`check_event_type`). Reading a file that holds such a type is not refused.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any, NamedTuple

import pyarrow as pa
import pyarrow.compute as pc

from testerkit.config_errors import ConfigError, did_you_mean
from testerkit.data._json_numbers import loads_numbers
from testerkit.data.events import (
    EVENT_CATALOG_VERSION,
    EVENT_CATALOG_VERSION_KEY,
    EVENT_TYPE_NAMES,
)
from testerkit.data.schema_dispatch import register_adapter
from testerkit.data.schema_versions import CURRENT_SCHEMA_VERSION, SchemaStore

# Old event type to the current one (Y274).
EVENT_TYPES: dict[str, str] = {
    "dialog.opened": "prompt.opened",
    "dialog.answer_offered": "prompt.answer_offered",
    "dialog.responded": "prompt.answered",
}

_KNOWN_TYPES = frozenset(EVENT_TYPE_NAMES)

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
        return _rename_event(data)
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
    stamp = (table.schema.metadata or {}).get(b"schema_version")
    if stamp == CURRENT_SCHEMA_VERSION[SchemaStore.EVENTS_ENVELOPE].encode():
        return table
    upgraded = _rename_event_table(_upgrade_prompt_table(table))
    if upgraded is table:
        return table
    # Stamped as what it is now: a server that does not know these names refuses the rows, and
    # they are sent again once it does.
    return upgraded.replace_schema_metadata(
        {
            b"schema_version": CURRENT_SCHEMA_VERSION[SchemaStore.EVENTS_ENVELOPE].encode(),
            EVENT_CATALOG_VERSION_KEY: EVENT_CATALOG_VERSION.encode(),
        }
    )


def _upgrade_prompt_table(table: pa.Table) -> pa.Table:
    """The prompt and auto-answer names, which only a file with ``dialog_id`` holds."""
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
    return table


# The names that saved data uses since its new format (Y277, Y357, Y358, Y367-Y369, Y375, Y376).
# Runs and events are read through these; channels not yet (``_rename_channel_event``,
# :func:`upgrade_channel_table`, :func:`upgrade_channel_record`). Each function gives data that
# already has the new names back unchanged.

# Event type to the one of the next format.
_RENAMED_TYPES = {
    "test.steps_discovered": "steps.discovered",
    "test.step_started": "step.started",
    "test.step_ended": "step.ended",
    "test.vector_started": "vector.started",
    "test.vector_ended": "vector.ended",
    "test.measurement": "measurement.recorded",
    "test.observation": "output.recorded",
    "site.completed": "site.ended",
    "sync.release": "sync.released",
    "fixture.instrument_connected": "instrument.connected",
    "fixture.instrument_disconnected": "instrument.disconnected",
    "fixture.identity_verified": "instrument.identity_verified",
    "instrument.configure": "instrument.configured",
    "channel.checkpoint": "channel.checkpointed",
    "file.checkpoint": "file.checkpointed",
}
# ``retry`` is the attempt of the step in the events of a step, else that of the vector (#466).
_STEP_RETRY = {"retry": "step_retry"}
_VECTOR_RETRY = {"retry": "vector_retry"}
_ROUTE_FIELDS = {"connection_name": "fixture_connection"}
# A reference to a role has its owner in front (Y80); ``role`` was a column of the file too.
_ROLE_FIELDS = {"role": "instrument_role"}
# The time of a reading in events and live documents; a run file's entry calls it ``timestamp``.
_READING_FIELDS = {"measurement_timestamp": "measured_at"}
# Current event type to its renamed fields, where the value stays the same.
_EVENT_FIELDS: dict[str, dict[str, str]] = {
    "site.ended": {"error_message": "message"},
    "step.started": _STEP_RETRY,
    "step.ended": _STEP_RETRY,
    "vector.started": _VECTOR_RETRY,
    "vector.ended": _VECTOR_RETRY,
    "measurement.recorded": _READING_FIELDS | _VECTOR_RETRY,
    "output.recorded": _VECTOR_RETRY,
    "route.closed": _ROUTE_FIELDS,
    "route.opened": _ROUTE_FIELDS,
    "instrument.connected": _ROLE_FIELDS,
    "instrument.disconnected": _ROLE_FIELDS,
    "instrument.identity_verified": _ROLE_FIELDS,
    "instrument.reserved": _ROLE_FIELDS,
    "instrument.released": _ROLE_FIELDS,
}
# Current types that an earlier file can have with an old field.
_RENAMED_FIELDS_ONLY = frozenset(
    {
        *_EVENT_FIELDS,
        "channel.started",
        "channel.ended",
    }
)

# What ``source_method`` of a channel said when the test's own code recorded the sample (Y367).
_OWN_CODE = frozenset({"observe", "stream", "remote"})

_IO_FIELDS = {
    "value_double": "value_float",
    "value_text": "value_str",
    "value_timestamp": "value_datetime",
}
_MEASUREMENT_FIELDS = {"timestamp": "measured_at"}
_DURATION_FIELDS = {"duration_s": "duration_seconds"}
# What a channel file, its metadata and a channel record call these. ``site`` is ``_rename_site``.
_CHANNEL_NAMES = {
    "source_method": "driver_method",
    "sample_interval": "sample_interval_seconds",
    "first_seen": "first_seen_at",
}

_LEAVES = ("bool", "int", "float", "str")
_CHANNEL_DESCRIPTOR = b"testerkit.channel_descriptor"
# The columns of a 0.7 segment that are not its values; the columns of a record are its fields.
_SEGMENT_COLUMNS = frozenset(
    {"received_at", "sampled_at", "source_method", "session_id", "sample_offset"}
)


def _move(data: dict[str, Any], old: str, new: str) -> None:
    if old in data:
        data[new] = data.pop(old)


def _move_all(data: dict[str, Any], renames: dict[str, str]) -> None:
    for old, new in renames.items():
        _move(data, old, new)


def _as_site_index(site: str | None) -> tuple[bool, int | None]:
    """Whether a saved ``site`` says which index it is, and that index.

    Digits are the index and empty is no site. A name (never only digits) does not say it.
    """
    if not site:
        return True, None
    if re.fullmatch("[0-9]+", site):
        return True, int(site)
    return False, None


def _rename_site(data: dict[str, Any]) -> None:
    """``site`` as ``site_index``. A site's name is left as it is (Y375)."""
    if "site" in data:
        known, index = _as_site_index(data["site"])
        if known:
            del data["site"]
            data["site_index"] = index


def _driver_method(source_method: str | None) -> str | None:
    """``source_method`` of a channel as ``driver_method``: empty for the test's own code (Y367)."""
    return "" if source_method in _OWN_CODE else source_method


def _rename_event(data: dict[str, Any]) -> dict[str, Any]:
    """*data*, one saved event, with the next names. Changed in place and returned."""
    event_type = data.get("event_type")
    if event_type in _RENAMED_TYPES:
        event_type = data["event_type"] = _RENAMED_TYPES[event_type]
    _move_all(data, _EVENT_FIELDS.get(event_type or "", {}))
    if event_type == "instrument.identity_verified":
        for side in ("expected", "actual"):
            if identity := data.get(side):
                _move(identity, "serial", "serial_number")
    elif event_type == "instrument.reserved" and "waited_ms" in data:
        waited = data.pop("waited_ms")
        data["waited_seconds"] = None if waited is None else waited / 1000
    return _rename_channel_event(data)


def _rename_channel_event(data: dict[str, Any]) -> dict[str, Any]:
    """The renamed fields of ``channel.started`` and ``channel.ended`` (Y367, Y375)."""
    event_type = data.get("event_type")
    if event_type == "channel.started":
        if "source_method" in data:
            method = data.pop("source_method")
            data["driver_method"] = _driver_method(method) or None
        _rename_site(data)
    elif event_type == "channel.ended":
        _rename_site(data)
    return data


def _rename_role_column(table: pa.Table) -> pa.Table:
    """The column ``role``, which only some events filled, as part of ``instrument_role``."""
    if "role" not in table.column_names:
        return table
    roles = table.column("role")
    table = table.drop_columns(["role"])
    if "instrument_role" not in table.column_names:
        return table.append_column("instrument_role", roles)
    index = table.column_names.index("instrument_role")
    both = pc.coalesce(table.column("instrument_role"), roles)  # type: ignore[attr-defined]  # pyarrow.compute stubs omit these
    return table.set_column(index, "instrument_role", both)


def _rename_event_table(table: pa.Table) -> pa.Table:
    """The rows of one event file with the next names, in the columns and in the JSON."""
    table = _rename_role_column(table)
    if not {"event_type", "json"} <= set(table.column_names):
        return table
    types = table.column("event_type").to_pylist()
    payloads = table.column("json").to_pylist()
    changed = False
    for row, event_type in enumerate(types):
        if event_type not in _RENAMED_TYPES and event_type not in _RENAMED_FIELDS_ONLY:
            continue
        saved = json.loads(payloads[row])
        data = _rename_event(json.loads(payloads[row]))
        if data == saved:
            continue
        types[row] = data["event_type"]
        payloads[row] = json.dumps(data, separators=(",", ":"))
        changed = True
    if not changed:
        return table
    for name, values in (("event_type", types), ("json", payloads)):
        index = table.column_names.index(name)
        table = table.set_column(index, name, pa.array(values, table.schema.field(name).type))
    return table


def _list_type(values: list[Any]) -> str:
    """``list[float]`` and the like for a list of one type, else ``list``."""
    kinds = {type(v) for v in values}
    if len(kinds) == 1:
        kind = kinds.pop()
        if kind.__name__ in _LEAVES:
            return f"list[{kind.__name__}]"
        if kind is list:
            inner = {_list_type(v) for v in values}
            if len(inner) == 1 and (one := inner.pop()) in {f"list[{n}]" for n in _LEAVES}:
                return f"list[{one}]"
    return "list"


def _upgrade_io_entry(entry: dict[str, Any]) -> None:
    value_type = entry.get("value_type")
    if value_type and value_type.startswith("scalar:"):
        entry["value_type"] = value_type.removeprefix("scalar:")
    elif value_type == "list" and entry.get("value_json") is not None:
        entry["value_type"] = _list_type(loads_numbers(entry["value_json"]))
    if entry.get("source_method") == _OLD_SOURCE:
        entry["source_method"] = _NEW_SOURCE


def _rename_in_entries(
    table: pa.Table,
    column: str,
    renames: dict[str, str],
    convert: Callable[[dict[str, Any]], None] | None = None,
) -> pa.Table:
    """A list-of-struct column with its fields renamed, if it has any of the old ones."""
    if column not in table.column_names:
        return table
    index = table.column_names.index(column)
    field = table.schema.field(index)
    if not pa.types.is_list(field.type) or not pa.types.is_struct(field.type.value_type):
        return table
    fields = list(field.type.value_type)
    if not any(f.name in renames for f in fields):
        return table
    new_type = pa.list_(pa.struct([f.with_name(renames.get(f.name, f.name)) for f in fields]))
    rows = table.column(index).to_pylist()
    for row, entries in enumerate(rows):
        if entries is None:
            continue
        rows[row] = [
            None if e is None else {renames.get(k, k): v for k, v in e.items()} for e in entries
        ]
        if convert is not None:
            for entry in rows[row]:
                if entry is not None:
                    convert(entry)
    return table.set_column(index, field.with_type(new_type), pa.array(rows, new_type))


def upgrade_run_table(table: pa.Table) -> pa.Table:
    """The rows of one run file with the next names.

    In ``inputs`` and ``outputs`` the value fields and ``value_type`` are renamed (Y368, Y369),
    and in ``measurements`` ``timestamp`` is ``measured_at`` (Y358). A list whose saved values
    are not all of one type stays ``list``.
    """
    for column in ("inputs", "outputs"):
        table = _rename_in_entries(table, column, _IO_FIELDS, _upgrade_io_entry)
    return _rename_in_entries(table, "measurements", _MEASUREMENT_FIELDS)


def _upgrade_io_columns(columns: dict[str, list[Any]]) -> None:
    """One document's inputs or outputs, a list per column, as :func:`_upgrade_io_entry` does."""
    _move_all(columns, _IO_FIELDS)
    names = [n for n in ("value_type", "value_json", "source_method") if n in columns]
    for row, values in enumerate(zip(*(columns[n] for n in names), strict=True)):
        entry = dict(zip(names, values, strict=True))
        _upgrade_io_entry(entry)
        for name in names:
            columns[name][row] = entry[name]


def upgrade_live_push(data: dict[str, Any]) -> dict[str, Any]:
    """*data*, one live push of wire version 2, as version 3. Changed in place and returned.

    A push of another version is returned as it is.
    """
    if data.get("v") != 2:
        return data
    data["v"] = 3
    if header := data.get("header"):
        _move_all(header["run"], _DURATION_FIELDS)
    for doc in data.get("upserts") or ():
        doc["v"] = 3
        for name in ("step", "vectors"):
            if row := doc.get(name):
                _move_all(row, _DURATION_FIELDS)
        if measurements := doc.get("measurements"):
            _move_all(measurements, _READING_FIELDS)
        for name in ("inputs", "outputs"):
            if columns := doc.get(name):
                _upgrade_io_columns(columns)
    return data


def _column_word(column_type: pa.DataType) -> str | None:
    """The ``value_type`` of a single value in a column of ``column_type``."""
    for word, is_type in (
        ("bool", pa.types.is_boolean),
        ("int", pa.types.is_integer),
        ("float", pa.types.is_floating),
        ("str", pa.types.is_string),
        ("datetime", pa.types.is_timestamp),
        ("dict", pa.types.is_struct),
        ("list", pa.types.is_list),
    ):
        if is_type(column_type):
            return word
    return None


def _channel_value_type(value_type: str, column_type: pa.DataType | None) -> str:
    """``value_type`` of a channel as Python writes the type (Y368)."""
    if value_type == "struct":
        return "dict"
    if value_type == "scalar:any":
        # A single value of a type the old word did not say: the column says it. 0.7 wrote no
        # such channel, so without a column the word stays.
        return (column_type is not None and _column_word(column_type)) or value_type
    shape, _, leaf = value_type.partition(":")
    if leaf in _LEAVES:
        if shape == "scalar":
            return leaf
        if shape == "array":
            return f"list[{leaf}]"
    # Lists of lists were all ``array:any``; the column says what is in them.
    if value_type == "array:any" and column_type is not None and pa.types.is_list(column_type):
        inner = column_type.value_type
        if pa.types.is_list(inner):
            for name, is_type in (
                ("bool", pa.types.is_boolean),
                ("int", pa.types.is_integer),
                ("float", pa.types.is_floating),
                ("str", pa.types.is_string),
            ):
                if is_type(inner.value_type):
                    return f"list[list[{name}]]"
    return "list" if value_type == "array:any" else value_type


# The fields of a 0.7 record, listed by the upgrade: they can have the names of our own columns.
_RECORD_FIELDS = b"testerkit.record_fields"


class RecordColumns(NamedTuple):
    """Which columns of a record segment are its fields and which are TesterKit's own."""

    fields: list[str]
    method: str
    interval: str | None


def record_columns(schema: pa.Schema, envelope: frozenset[str]) -> RecordColumns:
    """The columns of a record segment. ``envelope`` is the names of TesterKit's own columns in
    a segment of the current format, which tells the fields of any record but one of 0.7."""
    saved = (schema.metadata or {}).get(_RECORD_FIELDS)
    if saved is None:
        # Spacing belongs to the envelope of an array, but is user data in a record.
        fields = [
            name
            for name in schema.names
            if name not in envelope or name == "sample_interval_seconds"
        ]
        return RecordColumns(fields, "driver_method", None)
    fields = json.loads(saved)
    return RecordColumns(
        fields,
        "source_method" if "driver_method" in fields else "driver_method",
        None if "sample_interval_seconds" in fields else "sample_interval_seconds",
    )


def without_record_fields(metadata: dict[bytes, bytes]) -> dict[bytes, bytes]:
    """*metadata* for a table whose records are no longer in columns."""
    return {key: value for key, value in metadata.items() if key != _RECORD_FIELDS}


def _is_single_value_saved_as_struct(table: pa.Table) -> bool:
    """Whether a file 0.7 called ``struct`` holds single values: a NumPy number or text, such
    as ``np.float32``, was saved with the columns of an array, and no list in them.

    A record that 0.7's ``forward`` sent has those columns too, with its fields as one text in
    ``value``. Its ``sample_interval`` is empty; a NumPy value's never is.
    """
    names = table.column_names
    if not {"value", "sample_interval"} <= set(names):
        return False
    payload = set(names) - _SEGMENT_COLUMNS - {"sample_interval"}
    column_type = table.schema.field("value").type
    if payload != {"value"} or pa.types.is_list(column_type):
        return False
    if table.num_rows == 0:  # a schema alone: text is taken for a forwarded record
        return not pa.types.is_string(column_type)
    return table.column("sample_interval").null_count == 0


def _source_method_column(names: list[str]) -> int | None:
    """Where TesterKit's own ``source_method`` column is. 0.7 wrote it after a record's fields,
    one of which can have the same name, and before ``session_id``."""
    found = [at for at, name in enumerate(names) if name == "source_method"]
    if "session_id" in names:
        before = len(names) - 1 - names[::-1].index("session_id") - 1
        return before if before in found else None
    return found[-1] if found else None


def upgrade_channel_table(table: pa.Table) -> pa.Table:
    """A channel file, or a batch of its rows, with the next names, in columns and metadata.

    For a schema alone, pass ``schema.empty_table()``. A ``site`` that is a site's name, in the
    metadata or the column, is left as it is: the name does not say which index the site has.
    A file written by this release is returned as it is, and of a record only TesterKit's own
    columns are renamed: a field of a record can have any name.
    """
    names = table.column_names
    metadata = dict(table.schema.metadata or {})
    if metadata.get(b"schema_version") == CURRENT_SCHEMA_VERSION[SchemaStore.CHANNELS].encode():
        return table
    if _RECORD_FIELDS in metadata:  # upgraded before
        return table
    saved_metadata = dict(metadata)
    column_type = table.schema.field("value").type if "value" in names else None
    record = False

    if _CHANNEL_DESCRIPTOR in metadata:
        descriptor = json.loads(metadata[_CHANNEL_DESCRIPTOR])
        saved = dict(descriptor)
        if value_type := descriptor.get("value_type"):
            record = value_type in ("struct", "dict")
            if value_type == "struct" and _is_single_value_saved_as_struct(table):
                record, value_type = False, _column_word(column_type) or value_type
            descriptor["value_type"] = _channel_value_type(value_type, column_type)
        _move(descriptor, "first_seen", _CHANNEL_NAMES["first_seen"])
        _rename_site(descriptor)
        if descriptor != saved:
            text = json.dumps(descriptor, separators=(",", ":"), ensure_ascii=False)
            metadata[_CHANNEL_DESCRIPTOR] = text.encode()

    renamed: dict[int, tuple[str, pa.Array | pa.ChunkedArray]] = {}
    method_at = _source_method_column(names)
    own_method_twice = False
    if (at := method_at) is not None:
        method = _CHANNEL_NAMES["source_method"]
        if record:
            fields = names[2:at]  # after ``received_at`` and ``sampled_at``
            metadata[_RECORD_FIELDS] = json.dumps(fields).encode()
            if method in fields:  # ours keeps its old name, so that no name is there twice
                method = "source_method"
                # A field of that name took the value of ours: ours holds nothing more.
                own_method_twice = method in fields
        methods = [_driver_method(m) for m in table.column(at).to_pylist()]
        renamed[at] = (method, pa.array(methods, pa.utf8()))
    # The spacing of an array is beside ``value``. In a record it is a field, unless it comes
    # after TesterKit's own columns, as ``forward`` writes it.
    if "sample_interval" in names and "value" in names:
        at = names.index("sample_interval")
        if not record or (method_at is not None and at > method_at):
            renamed[at] = (_CHANNEL_NAMES["sample_interval"], table.column(at))
    if not record:
        if "site" in names:
            at = names.index("site")
            sites = [_as_site_index(s) for s in table.column(at).to_pylist()]
            if all(known for known, _ in sites):
                renamed[at] = ("site_index", pa.array([i for _, i in sites], pa.int64()))

    if not renamed and metadata == saved_metadata:
        return table
    for at, (new, values) in renamed.items():
        table = table.set_column(at, pa.field(new, values.type), values)
    if own_method_twice and method_at is not None:
        table = table.remove_column(method_at)
    return table.replace_schema_metadata(metadata or None)


def upgrade_channel_record(data: dict[str, Any]) -> dict[str, Any]:
    """*data*, one channel record as it is sent, with the next names. Changed in place and returned.

    A record is a channel's descriptor, or a chunk of its samples with one list per column.
    A ``site`` that is a site's name is left as it is, as in :func:`upgrade_channel_table`.
    Without the column's type, ``array:any`` is ``list``.
    """
    if data.get("value_type"):
        data["value_type"] = _channel_value_type(data["value_type"], None)
    if "source_method" in data:
        methods = data.pop("source_method")
        data[_CHANNEL_NAMES["source_method"]] = (
            [_driver_method(m) for m in methods]
            if isinstance(methods, list)
            else _driver_method(methods)
        )
    # As in a file: a record's own key can have this name, an array's spacing is beside ``value``.
    if "value" in data:
        _move(data, "sample_interval", _CHANNEL_NAMES["sample_interval"])
    _move(data, "first_seen", _CHANNEL_NAMES["first_seen"])
    _rename_site(data)
    return data


def _as_saved(table: pa.Table) -> pa.Table:
    return table


# Event files of 0.7.x are of epoch 0.2; development builds wrote 0.3 and 0.4 since. The rename
# is one adapter, on the envelope; the payload catalog of the same files needs nothing more. Run
# files of 0.7.x are of epoch 0.2.
for _version in ("0.2", "0.3", "0.4"):
    register_adapter(SchemaStore.EVENTS_ENVELOPE, _version, upgrade_event_table)
    register_adapter(SchemaStore.EVENT_CATALOG, _version, _as_saved)
register_adapter(SchemaStore.RUNS, "0.2", upgrade_run_table)
register_adapter(SchemaStore.CHANNELS, "0.2", upgrade_channel_table)


_NEVER_WRITTEN = "it was removed in 0.8.0 because nothing wrote it"
# Types that no release ever wrote, and what to do about a filter that asks for one.
_REMOVED_TYPES = {
    "diagnostic.warning": "use 'warning.raised'",
    "fixture.calibration_warning": "use 'warning.raised'",
    "diagnostic.error": _NEVER_WRITTEN,
    "fixture.uut_scanned": _NEVER_WRITTEN,
}


def is_unknown_event_type(event_type: str | None) -> bool:
    """Whether *event_type* is a name that no event type has or had."""
    return bool(event_type) and event_type not in {
        *_KNOWN_TYPES,
        *EVENT_TYPES,
        *_RENAMED_TYPES,
        *_REMOVED_TYPES,
    }


def check_event_type(event_type: str | None) -> None:
    """Refuse to filter by a type that no event has, or by an old name.

    Raises:
        ConfigError: *event_type* is an old name, or no event type.
    """
    if event_type in EVENT_TYPES or event_type in _RENAMED_TYPES:
        new = EVENT_TYPES.get(event_type) or _RENAMED_TYPES[event_type]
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
