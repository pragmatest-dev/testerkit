"""Exports of a run without a station, of a retried test and of a session, and exports that fail."""

from __future__ import annotations

import csv
import os
import stat
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from click.testing import CliRunner, Result

from testerkit.cli import main
from testerkit.cli import runs as runs_cli
from testerkit.data._atomic import atomic_output
from testerkit.data.events import (
    MeasurementRecorded,
    RunEnded,
    RunStarted,
    StepEnded,
    StepStarted,
)
from testerkit.data.subscribers import get_subscriber_class, replay_to_subscriber

FORMATS = ["csv", "json", "stdf", "hdf5", "tdms", "mdf4"]
_PACKAGES = {"stdf": "Semi_ATE.STDF", "hdf5": "h5py", "tdms": "nptdms", "mdf4": "asammdf"}
_STARTED = datetime(2026, 3, 4, 10, 0, 0, tzinfo=UTC)


def _events(*attempts: float, output: Any = None, serial: str = "SN1") -> list[Any]:
    """A run without a station, with one reading for each attempt of one step."""
    ids: dict[str, Any] = {"session_id": uuid4(), "run_id": uuid4(), "occurred_at": _STARTED}
    step: dict[str, Any] = {**ids, "step_name": "test_rail", "step_index": 0}
    events: list[Any] = [
        RunStarted(**ids, uut_serial_number=serial, uut_part_number="PN1"),
    ]
    for retry, value in enumerate(attempts):
        events += [
            StepStarted(**step, step_path="test_rail", step_retry=retry),
            MeasurementRecorded(
                **step,
                step_path="test_rail",
                step_retry=retry,
                measurement_name="v_rail",
                value=value,
                outcome="passed",
                outputs={} if output is None else {"mode": output},
            ),
            StepEnded(**step, step_path="test_rail", step_retry=retry, outcome="passed"),
        ]
    events.append(RunEnded(**ids, outcome="passed"))
    return events


def _export(fmt: str, events: list[Any], out: Path) -> Path:
    if fmt in _PACKAGES:
        pytest.importorskip(_PACKAGES[fmt])
    cls = get_subscriber_class(fmt)
    assert cls is not None
    written: list[Any] = []
    subscriber = cls(out, on_output=written.append)  # type: ignore[call-arg]
    replay_to_subscriber(subscriber, [e.model_dump(mode="json") for e in events])
    return written[0].path


def _files(out: Path) -> list[Path]:
    return [p for p in out.rglob("*") if p.is_file()]


@pytest.mark.parametrize("fmt", FORMATS)
def test_run_without_a_station_exports(fmt: str, tmp_path: Path) -> None:
    path = _export(fmt, _events(3.3), tmp_path)

    assert path.stat().st_size > 0
    assert _files(tmp_path) == [path]


def test_stdf_without_a_station(tmp_path: Path) -> None:
    path = _export("stdf", _events(2.0, 5.0), tmp_path)
    from Semi_ATE.STDF import MIR, PTR  # pyright: ignore[reportMissingImports]

    data = path.read_bytes()
    node_names, results, offset = [], [], 0
    while offset < len(data):
        length = int.from_bytes(data[offset : offset + 2], "little")
        record = data[offset : offset + 4 + length]
        offset += 4 + length
        if (record[2], record[3]) == (1, 10):
            node_names.append(MIR("V4", "<", record).get_value("NODE_NAM"))
        elif (record[2], record[3]) == (15, 10):
            results.append(PTR("V4", "<", record).get_value("RESULT"))
    assert node_names == [""]
    assert results == [2.0, 5.0]


def test_tdms_retried_without_a_station(tmp_path: Path) -> None:
    path = _export("tdms", _events(2.0, 5.0), tmp_path)
    from nptdms import TdmsFile  # pyright: ignore[reportMissingImports]

    with TdmsFile.open(path) as tdms:
        assert tdms.properties["station_definition"] == ""
        assert list(tdms["test_rail"]["v_rail"][:]) == [2.0, 5.0]


def test_tdms_holds_a_text_output(tmp_path: Path) -> None:
    path = _export("tdms", _events(3.3, output="fast"), tmp_path)
    from nptdms import TdmsFile  # pyright: ignore[reportMissingImports]

    with TdmsFile.open(path) as tdms:
        assert list(tdms["test_rail"]["out_mode"][:]) == ["fast"]


def test_hdf5_without_a_station(tmp_path: Path) -> None:
    path = _export("hdf5", _events(3.3), tmp_path)
    import h5py  # pyright: ignore[reportMissingImports]

    with h5py.File(path, "r") as f:
        assert f.attrs["station_definition"] == ""
        reading = f["steps/test_rail/vectors/0/measurements/v_rail"]
        assert reading[()] == 3.3  # pyright: ignore[reportIndexIssue]


def test_mdf4_holds_the_unit_and_the_run(tmp_path: Path) -> None:
    events = _events(3.3)
    path = _export("mdf4", events, tmp_path)
    from asammdf import MDF  # pyright: ignore[reportMissingImports]

    with MDF(path) as mdf:
        root = ET.fromstring(mdf.header.comment)
        start = mdf.header.start_time
    assert {e.get("name"): e.text for e in root.iter("e")} == {
        "run_id": str(events[0].run_id),
        "started_at": _STARTED.isoformat(),
        "outcome": "passed",
        "uut_serial_number": "SN1",
        "uut_part_number": "PN1",
    }
    assert start == _STARTED


def _break_writer(fmt: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the format's writer stop part way, with part of a file written."""

    def stop(path: Any) -> None:
        Path(path).write_bytes(b"partial")
        raise OSError("disk full")

    if fmt == "csv":
        monkeypatch.setattr(csv.DictWriter, "writerow", lambda *_: _raise())
    elif fmt == "json":
        monkeypatch.setattr(Path, "write_text", lambda self, *_, **__: stop(self))
    elif fmt == "stdf":
        real = Path.write_bytes

        def write_bytes(self: Path, data: bytes) -> None:
            real(self, data[:4])
            _raise()

        monkeypatch.setattr(Path, "write_bytes", write_bytes)
    elif fmt == "hdf5":
        h5py = pytest.importorskip("h5py")
        monkeypatch.setattr(h5py.Group, "create_dataset", lambda *_, **__: _raise())
    elif fmt == "tdms":
        nptdms = pytest.importorskip("nptdms")
        monkeypatch.setattr(nptdms.TdmsWriter, "write_segment", lambda *_: _raise())
    else:
        asammdf = pytest.importorskip("asammdf")
        monkeypatch.setattr(asammdf.MDF, "save", lambda _, path, **__: stop(path))


def _raise() -> None:
    raise OSError("disk full")


@pytest.mark.parametrize("fmt", FORMATS)
def test_failed_export_leaves_the_earlier_file(
    fmt: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    events = _events(3.3)
    path = _export(fmt, events, tmp_path)
    before = path.read_bytes()
    _break_writer(fmt, monkeypatch)

    with pytest.raises(OSError, match="disk full"):
        _export(fmt, events, tmp_path)

    assert _files(tmp_path) == [path]
    assert path.read_bytes() == before


def test_export_command_gives_one_line(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("h5py")
    events = [e.model_dump(mode="json") for e in _events(3.3)]
    _break_writer("hdf5", monkeypatch)
    monkeypatch.setattr(runs_cli, "_whole_run_id", lambda run_id, _: run_id)
    monkeypatch.setattr(runs_cli, "_read_events_by_id", lambda *_: (events, "run_id"))

    result = CliRunner().invoke(
        main,
        ["export", "abc", "-f", "hdf5", "-o", str(tmp_path), "--data-dir", "unused"],
    )

    assert result.exit_code == 1
    error = [line for line in result.output.splitlines() if not line.startswith("Matched")]
    assert len(error) == 1
    assert error[0].startswith("Error: hdf5 export failed: ")
    assert _files(tmp_path) == []


def test_mdf4_writes_a_control_character_as_text(tmp_path: Path) -> None:
    events = _events(3.3, serial="01\x1d21\x00")
    path = _export("mdf4", events, tmp_path)
    from asammdf import MDF  # pyright: ignore[reportMissingImports]

    with MDF(path) as mdf:
        root = ET.fromstring(mdf.header.comment)
    values = {e.get("name"): e.text for e in root.iter("e")}
    assert values["uut_serial_number"] == "01\\x1d21\\x00"


@pytest.mark.parametrize("fmt", FORMATS)
def test_export_keeps_a_link_and_the_mode_of_its_target(fmt: str, tmp_path: Path) -> None:
    out, elsewhere = tmp_path / "out", tmp_path / "elsewhere"
    events = _events(3.3)
    path = _export(fmt, events, out)
    elsewhere.mkdir()
    target = elsewhere / "kept"
    path.rename(target)
    target.write_bytes(b"old")
    target.chmod(0o640)
    path.symlink_to(target)

    _export(fmt, events, out)

    assert path.is_symlink()
    assert target.read_bytes() != b"old"
    assert stat.S_IMODE(target.stat().st_mode) == 0o640
    assert _files(elsewhere) == [target]


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0, reason="needs a user who is not root"
)
@pytest.mark.parametrize("fmt", FORMATS)
def test_export_refuses_a_read_only_file(fmt: str, tmp_path: Path) -> None:
    events = _events(3.3)
    path = _export(fmt, events, tmp_path)
    before = path.read_bytes()
    path.chmod(0o444)

    with pytest.raises(PermissionError) as error:
        _export(fmt, events, tmp_path)

    assert error.value.filename == str(path)
    assert path.read_bytes() == before


def test_writer_error_names_the_output_file(tmp_path: Path) -> None:
    h5py = pytest.importorskip("h5py")
    out_file = tmp_path / "run.hdf5"

    with pytest.raises(OSError) as error, atomic_output(out_file) as partial:
        h5py.File(partial / "below", "w")

    assert str(out_file) in str(error.value)
    assert ".run." not in str(error.value)


def test_replace_error_names_the_output_file(tmp_path: Path) -> None:
    out_file = tmp_path / "run.csv"
    out_file.mkdir()

    with pytest.raises(OSError) as error, atomic_output(out_file) as partial:
        partial.write_text("x")

    assert str(error.value).endswith(f": '{out_file}'")
    assert _files(tmp_path) == []


def _export_command(
    fmt: str, out: Path, monkeypatch: pytest.MonkeyPatch, error: Exception
) -> Result:
    """Run ``testerkit export`` on a run whose exporter raises *error*."""
    cls = get_subscriber_class(fmt)
    assert cls is not None

    def broken(*_: Any) -> None:
        raise error

    events = [e.model_dump(mode="json") for e in _events(3.3)]
    monkeypatch.setattr(runs_cli, "_whole_run_id", lambda run_id, _: run_id)
    monkeypatch.setattr(runs_cli, "_read_events_by_id", lambda *_: (events, "run_id"))
    monkeypatch.setattr(cls, "on_event", broken)
    args = ["export", "abc", "-f", fmt, "-o", str(out), "--data-dir", "unused"]
    return CliRunner().invoke(main, args)


def test_export_command_keeps_the_traceback_of_a_program_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    error = TypeError("a fault in the program")

    result = _export_command("csv", tmp_path, monkeypatch, error)

    assert result.exception is error
    assert "export failed" not in result.output


@pytest.mark.parametrize("fmt", ["stdf", "mdf4"])
def test_export_command_gives_one_line_for_a_writer_error(
    fmt: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip(_PACKAGES[fmt])
    cls = get_subscriber_class(fmt)
    assert cls is not None
    error = cls.write_errors[0]("the library\nsays no")

    result = _export_command(fmt, tmp_path, monkeypatch, error)

    assert result.exit_code == 1
    assert f"Error: {fmt} export failed: " in result.output
    assert len(result.output.splitlines()) == 2


@pytest.mark.parametrize("fmt", FORMATS)
def test_export_of_a_session_writes_one_file_for_each_run(
    fmt: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Also when a run has no measurements or its export fails (#118)."""
    if fmt in _PACKAGES:
        pytest.importorskip(_PACKAGES[fmt])
    cls = get_subscriber_class(fmt)
    assert cls is not None
    units = [_events(3.3, serial="A-1"), _events(5.0, serial="A-2")]
    empty, broken = _events(serial="A-3"), _events(1.0, serial="A-4")
    runs = {
        str(events[0].run_id): [e.model_dump(mode="json") for e in events]
        for events in [*units, empty, broken]
    }
    session = [e for events in runs.values() for e in events]
    monkeypatch.setattr(runs_cli, "_whole_run_id", lambda run_id, _: run_id)
    monkeypatch.setattr(
        runs_cli,
        "_read_events_by_id",
        lambda key, _: (runs[key], "run_id") if key in runs else (session, "session_id"),
    )
    on_event = cls.on_event

    def on_event_or_fail(self: Any, event: Any) -> None:
        if getattr(event, "uut_serial_number", None) == "A-4":
            raise OSError("disk full")
        on_event(self, event)

    monkeypatch.setattr(cls, "on_event", on_event_or_fail)
    args = ["export", "abc", "-f", fmt, "-o", str(tmp_path), "--data-dir", "unused"]

    result = CliRunner().invoke(main, args)

    ids = [run_id[:8] for run_id in runs]
    assert result.exit_code == 1, result.output
    assert f"Error: run {ids[3]}: {fmt} export failed: disk full" in result.output
    listed = [line for line in result.output.splitlines() if line.startswith("Exported: ")]
    assert sorted(Path(line.removeprefix("Exported: ")) for line in listed) == sorted(
        _files(tmp_path)
    )
    names = {path.stem for path in _files(tmp_path)}
    assert set(ids[:2]) <= names <= set(ids[:3])
    if fmt == "csv":
        # CSV writes no file for a run without measurements, and says which.
        assert names == set(ids[:2])
        assert f"No file written: run {ids[2]} has no measurements." in result.output
        for run_id, serial in zip(ids, ["A-1", "A-2"], strict=False):
            with (tmp_path / f"{run_id}.csv").open(newline="") as f:
                rows = list(csv.DictReader(f))
            assert [(r["run_id"][:8], r["uut_serial_number"]) for r in rows] == [(run_id, serial)]
