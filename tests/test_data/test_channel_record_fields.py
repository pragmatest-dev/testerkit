"""A record in a channel keeps every field (Y311)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from testerkit.data.channels.models import ChannelSample
from testerkit.data.channels.store import ChannelStore


def _saved(tmp_path: Path, *sessions: Callable[[ChannelStore], object]) -> list[dict[str, Any]]:
    """The records of ``status`` as a later reader gets them, after each of *sessions* wrote."""
    for session in sessions:
        writer = ChannelStore(tmp_path, uuid4())
        session(writer)
        writer.close()
    reader = ChannelStore(tmp_path, uuid4(), index=True)
    reader.open()
    try:
        return reader.query("status").column("value").to_pylist()
    finally:
        reader.close()


def _one_by_one(*records: dict[str, Any]) -> Callable[[ChannelStore], object]:
    def write(store: ChannelStore) -> None:
        for record in records:
            store.write("status", record)

    return write


def _block(*records: dict[str, Any]) -> Callable[[ChannelStore], object]:
    return lambda store: store.write_many("status", list(records))


@pytest.mark.parametrize("write", [_one_by_one, _block], ids=["one_by_one", "block"])
def test_a_new_field_is_saved_and_empty_in_the_samples_before(tmp_path: Path, write: Any) -> None:
    saved = _saved(tmp_path, write({"a": 1.0}, {"a": 2.0, "b": 3.0}))

    assert saved == [{"a": 1.0, "b": None}, {"a": 2.0, "b": 3.0}]


@pytest.mark.parametrize("write", [_one_by_one, _block], ids=["one_by_one", "block"])
def test_a_left_out_field_is_empty(tmp_path: Path, write: Any) -> None:
    saved = _saved(tmp_path, write({"a": 1.0, "b": 2.0}, {"a": 3.0}))

    assert saved == [{"a": 1.0, "b": 2.0}, {"a": 3.0, "b": None}]


@pytest.mark.parametrize("write", [_one_by_one, _block], ids=["one_by_one", "block"])
def test_an_empty_first_value_does_not_fix_the_type(tmp_path: Path, write: Any) -> None:
    saved = _saved(tmp_path, write({"a": 1.0, "b": None}, {"a": 1.0, "b": 2.0}))

    assert saved == [{"a": 1.0, "b": None}, {"a": 1.0, "b": 2.0}]


def test_a_field_that_changes_its_type_is_refused(tmp_path: Path) -> None:
    store = ChannelStore(tmp_path, uuid4())
    store.write("status", {"a": 1.0, "b": None})
    store.write("status", {"a": 1.0, "b": 2.0})

    with pytest.raises(ValueError, match="'status': field 'b': a str value cannot be stored"):
        store.write("status", {"a": 1.0, "b": "high"})
    store.close()


@pytest.mark.parametrize("write", [_one_by_one, _block], ids=["one_by_one", "block"])
def test_a_record_can_have_the_same_fields_as_a_waveform(tmp_path: Path, write: Any) -> None:
    record = {"value": [1.0, 2.0], "sample_interval_seconds": "unknown"}
    assert _saved(tmp_path, write(record)) == [record]


def test_a_field_named_value_is_one_field_among_the_others(tmp_path: Path) -> None:
    saved = _saved(tmp_path, _one_by_one({"a": 1.0}, {"a": 2.0, "value": 3.0}))

    assert saved == [{"a": 1.0, "value": None}, {"a": 2.0, "value": 3.0}]


def test_the_writing_session_reads_every_field(tmp_path: Path) -> None:
    store = ChannelStore(tmp_path, uuid4(), flush_threshold=1)
    store.write("status", {"a": 1.0})
    store.write("status", {"a": 2.0, "b": 3.0})

    rows = store.query("status").to_pylist()
    store.close()

    assert [r["value"] for r in rows] == [{"a": 1.0, "b": None}, {"a": 2.0, "b": 3.0}]


def test_a_live_reader_sees_a_new_field(tmp_path: Path) -> None:
    store = ChannelStore(tmp_path, uuid4())
    received: list[ChannelSample] = []
    store.on_channel("status", received.append)
    store.write("status", {"a": 1.0})
    store.write("status", {"a": 2.0, "b": 3.0})
    store.close()

    assert [s.value for s in received] == [{"a": 1.0}, {"a": 2.0, "b": 3.0}]


def test_two_sessions_with_other_fields_are_read_together(tmp_path: Path) -> None:
    saved = _saved(tmp_path, _one_by_one({"a": 1.0}), _one_by_one({"b": 2.0}))

    assert saved == [{"a": 1.0, "b": None}, {"a": None, "b": 2.0}]
