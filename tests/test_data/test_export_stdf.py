"""Tests for STDF V4 subscriber."""

from __future__ import annotations

import struct
import unicodedata
import warnings
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, Mock
from uuid import uuid4

import pytest

pytest.importorskip("Semi_ATE")
from Semi_ATE.STDF import FAR, MIR, MRR, PCR, PIR, PRR, PTR  # pyright: ignore[reportMissingImports]
from Semi_ATE.STDF.STDR import STDR  # pyright: ignore[reportMissingImports]

from testerkit.cli.runs import _read_events_by_id
from testerkit.data._json_safe import is_simple, keeps_value
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.event_log import EventLog
from testerkit.data.events import (
    MeasurementRecorded,
    RunEnded,
    RunStarted,
    StepsDiscovered,
    StepStarted,
    VectorEnded,
    VectorStarted,
)
from testerkit.data.exporters._stdf_test_number import _canonical_json, stdf_test_number
from testerkit.data.exporters.stdf import (
    _UNIT_SPELLINGS,
    StdfSubscriber,
    _build_ptr,
    _stdf_text,
)
from testerkit.data.models import TestRun
from testerkit.data.subscribers import replay_to_subscriber
from testerkit.models.names_and_units import (
    SI_PREFIX_EXPONENTS,
    get_names_and_units,
    resolve_unit,
)
from tests.test_execution.inner_run import INI, run_pytest

START = datetime(2026, 3, 4, 10, 0, 0, tzinfo=UTC)
END = datetime(2026, 3, 4, 10, 5, 0, tzinfo=UTC)


def _read_records(path: Path) -> list[STDR]:
    """Parse STDF binary into record objects using Semi-ATE-STDF."""
    data = path.read_bytes()
    records = []
    offset = 0

    record_map = {
        (0, 10): FAR,
        (1, 10): MIR,
        (5, 10): PIR,
        (15, 10): PTR,
        (5, 20): PRR,
        (1, 20): MRR,
        (1, 30): PCR,
    }

    while offset < len(data):
        if offset + 4 > len(data):
            break
        rec_len, rec_typ, rec_sub = struct.unpack_from("<HBB", data, offset)
        record_bytes = data[offset : offset + 4 + rec_len]
        offset += 4 + rec_len

        cls = record_map.get((rec_typ, rec_sub))
        if cls is not None:
            rec = cls()
            rec(endian="<", record=record_bytes)
            records.append(rec)

    return records


class TestStdfSubscriber:
    """Test the event-driven subscriber path."""

    def _write_via_subscriber(
        self,
        test_run: TestRun,
        tmp_path: Path,
        replay: Callable[[TestRun, Any], None],
    ) -> Path:
        sub = StdfSubscriber(tmp_path)
        sub.open()
        replay(test_run, sub)
        sub.close()
        run_id = str(test_run.run_id)[:8]
        return tmp_path / "exports" / "stdf" / f"{run_id}.stdf"

    def test_creates_file(
        self,
        realistic_test_run: TestRun,
        tmp_path: Path,
        replay_events: Callable[[TestRun, Any], None],
    ):
        result = self._write_via_subscriber(
            realistic_test_run,
            tmp_path,
            replay_events,
        )
        assert result.exists()
        assert result.stat().st_size > 0

    def test_record_sequence(
        self,
        realistic_test_run: TestRun,
        tmp_path: Path,
        replay_events: Callable[[TestRun, Any], None],
    ):
        result = self._write_via_subscriber(
            realistic_test_run,
            tmp_path,
            replay_events,
        )
        records = _read_records(result)
        types = [r.id for r in records]
        assert types[0] == "FAR"
        assert types[1] == "MIR"
        assert types[-3] == "PRR"
        assert types[-2] == "PCR"
        assert types[-1] == "MRR"

    def test_ptr_count(
        self,
        realistic_test_run: TestRun,
        tmp_path: Path,
        replay_events: Callable[[TestRun, Any], None],
    ):
        result = self._write_via_subscriber(
            realistic_test_run,
            tmp_path,
            replay_events,
        )
        records = _read_records(result)
        ptrs = [r for r in records if r.id == "PTR"]
        expected = sum(len(v.measurements) for s in realistic_test_run.steps for v in s.vectors)
        assert len(ptrs) == expected

    def test_mir_metadata(
        self,
        realistic_test_run: TestRun,
        tmp_path: Path,
        replay_events: Callable[[TestRun, Any], None],
    ):
        result = self._write_via_subscriber(
            realistic_test_run,
            tmp_path,
            replay_events,
        )
        records = _read_records(result)
        mir = records[1]
        assert mir.get_value("NODE_NAM") == "station_alpha"
        assert mir.get_value("PART_TYP") == "PN-200"

    @pytest.mark.parametrize(
        ("phase", "run_rehearsal", "mode"),
        [("development", None, "D"), ("production", None, "P"), ("production", True, "D")],
    )
    def test_mir_mode_says_whether_the_run_counts(
        self,
        phase: str,
        run_rehearsal: bool | None,
        mode: str,
        realistic_test_run: TestRun,
        tmp_path: Path,
        replay_events: Callable[[TestRun, Any], None],
    ):
        realistic_test_run.test_phase = phase
        realistic_test_run.run_rehearsal = run_rehearsal
        result = self._write_via_subscriber(realistic_test_run, tmp_path, replay_events)
        assert _read_records(result)[1].get_value("MODE_COD") == mode

    def test_far_version(
        self,
        realistic_test_run: TestRun,
        tmp_path: Path,
        replay_events: Callable[[TestRun, Any], None],
    ):
        result = self._write_via_subscriber(
            realistic_test_run,
            tmp_path,
            replay_events,
        )
        records = _read_records(result)
        far = records[0]
        assert far.get_value("CPU_TYPE") == 2
        assert far.get_value("STDF_VER") == 4

    def test_ptr_values(
        self,
        realistic_test_run: TestRun,
        tmp_path: Path,
        replay_events: Callable[[TestRun, Any], None],
    ):
        result = self._write_via_subscriber(
            realistic_test_run,
            tmp_path,
            replay_events,
        )
        records = _read_records(result)
        ptrs = [r for r in records if r.id == "PTR"]
        first = ptrs[0]
        result_value = first.get_value("RESULT")
        test_txt = first.get_value("TEST_TXT")
        assert isinstance(result_value, float)
        assert isinstance(test_txt, str)
        assert abs(result_value - 3.30) < 0.01
        assert "vout" in test_txt
        assert first.get_value("UNITS") == "V"

    def test_null_value_flagged(
        self,
        realistic_test_run: TestRun,
        tmp_path: Path,
        replay_events: Callable[[TestRun, Any], None],
    ):
        """value=None measurements have TEST_FLG bit 1 (0x02) set: no valid result."""
        result = self._write_via_subscriber(
            realistic_test_run,
            tmp_path,
            replay_events,
        )
        records = _read_records(result)
        ptrs = [r for r in records if r.id == "PTR"]

        def _txt(p: STDR) -> str:
            t = p.get_value("TEST_TXT")
            assert isinstance(t, str)
            return t

        broken = next(p for p in ptrs if "broken_sensor" in _txt(p))
        test_flg = broken.get_value("TEST_FLG")
        assert isinstance(test_flg, list)
        assert int("".join(test_flg), 2) & 0x02

    def test_prr_part_id(
        self,
        realistic_test_run: TestRun,
        tmp_path: Path,
        replay_events: Callable[[TestRun, Any], None],
    ):
        result = self._write_via_subscriber(
            realistic_test_run,
            tmp_path,
            replay_events,
        )
        records = _read_records(result)
        prr = next(r for r in records if r.id == "PRR")
        assert prr.get_value("PART_ID") == "UUT-001"

    def test_site_num_single_uut_is_zero(
        self,
        realistic_test_run: TestRun,
        tmp_path: Path,
        replay_events: Callable[[TestRun, Any], None],
    ):
        """A single-UUT run (site_index defaults to 0) emits SITE_NUM 0 on
        every part record (PIR/PTR/PRR) — 0-based, per the site_index contract."""
        result = self._write_via_subscriber(
            realistic_test_run,
            tmp_path,
            replay_events,
        )
        records = _read_records(result)
        part_records = [r for r in records if r.id in ("PIR", "PTR", "PRR")]
        assert part_records  # sanity: the run produced part records
        for r in part_records:
            assert r.get_value("SITE_NUM") == 0


# ── Built from events, read back as bytes ───────────────────────────

FAILED_BIT = 0x80
NO_VERDICT = 0x40
NOT_EXECUTED = 0x10
NO_RESULT = 0x02


class _Run:
    """The events of one run, in the order a run emits them."""

    def __init__(self, **started: Any) -> None:
        self.ids: dict[str, Any] = {"session_id": uuid4(), "run_id": uuid4()}
        self.events: list[Any] = [
            RunStarted(**self.ids, occurred_at=START, uut_serial_number="SN1", **started)
        ]
        self.plan: list[dict[str, Any]] = []

    def step(
        self,
        path: str,
        sweeps: dict[str, list[Any]] | None = None,
        outer: dict[str, list[Any]] | None = None,
        stdf_values: dict[str, list[Any]] | None = None,
    ) -> None:
        self.plan.append(
            {
                **({} if stdf_values is None else {"stdf_values": stdf_values}),
                "step_path": path,
                "step_index": len(self.plan),
                "sweeps": [{name: values} for name, values in (sweeps or {}).items()],
                "outer_sweeps": [{name: values} for name, values in (outer or {}).items()],
            }
        )

    def reading(
        self,
        path: str,
        name: str,
        value: float | None = 1.0,
        outcome: str | None = "passed",
        *,
        conditions: dict[str, Any] | None = None,
        enclosing: dict[str, Any] | None = None,
        seen: dict[str, Any] | None = None,
        vector: int | None = None,
        outer: int | None = None,
        attempt: int = 0,
        step: int | None = None,
        **limits: Any,
    ) -> None:
        """A reading of step *path*: *enclosing* are the values around the step,
        *conditions* those of its vector, *seen* what the test held when it read.
        *step* is the step's position, for a path that two steps have."""
        planned = [e["step_index"] for e in self.plan if e["step_path"] == path]
        at: dict[str, Any] = {
            "step_name": path.rsplit("/", 1)[-1],
            "step_index": step if step is not None else next(iter(planned), 100),
            "step_path": path,
            "vector_outer_index": outer,
        }
        self.events.append(StepStarted(**self.ids, **at, inputs=enclosing or {}))
        if conditions is not None:
            vector = vector or 0
            self.events.append(
                VectorStarted(
                    **self.ids, **at, vector_index=vector, vector_retry=attempt, inputs=conditions
                )
            )
        self.events.append(
            MeasurementRecorded(
                **self.ids,
                **at,
                vector_index=vector,
                vector_retry=attempt,
                measurement_name=name,
                value=value,
                outcome=outcome,
                inputs=seen if seen is not None else (conditions or enclosing or {}),
                **limits,
            )
        )
        if conditions is not None:
            self.events.append(
                VectorEnded(
                    **self.ids,
                    **at,
                    vector_index=vector or 0,
                    vector_retry=attempt,
                    inputs=conditions,
                )
            )

    def at(self, path: str, outer: int | None = None) -> dict[str, Any]:
        planned = [e["step_index"] for e in self.plan if e["step_path"] == path]
        return {
            "step_name": path,
            "step_index": next(iter(planned), 100),
            "step_path": path,
            "vector_outer_index": outer,
        }

    def emit(self, event: type, path: str, outer: int | None = None, **fields: Any) -> None:
        """One event of a step, for the shapes that ``reading`` can't make."""
        self.events.append(event(**self.ids, **self.at(path, outer), **fields))

    def read(self, path: str, name: str, vector: int | None, attempt: int = 0, **seen: Any) -> None:
        self.emit(
            MeasurementRecorded,
            path,
            vector_index=vector,
            vector_retry=attempt,
            measurement_name=name,
            value=1.0,
            outcome="passed",
            inputs=seen,
        )

    def looping_test(self, values: dict[str, Any], vins: list[int], **held: Any) -> None:
        """A test that takes ``vectors``, as its events come: when the test has *values* of its
        own, a vector around the whole test, and the loop's vectors inside it. *held* is what
        the test configured before its loop."""
        self.emit(StepStarted, "rail")
        if values:
            self.emit(VectorStarted, "rail", vector_index=0, inputs=values)
            self.read("rail", "before", 0, **{**values, **held})
        for index, vin in enumerate(vins):
            loop = {"vector_index": index, "vector_retry": 1}
            inputs = {**values, **held, "vin": vin}
            self.emit(VectorStarted, "rail", **loop, inputs=inputs)
            self.read("rail", "v", index, 1, **inputs)
            self.emit(VectorEnded, "rail", **loop, inputs=inputs)
        if values:
            self.read("rail", "after", 0, **{**values, **held})
            self.emit(VectorEnded, "rail", vector_index=0, inputs=values)

    def write(self, out: Path, outcome: str | None = "passed", *, ended: bool = True) -> bytes:
        sub = StdfSubscriber(out / str(self.ids["run_id"]))
        sub.open()
        first, *rest = self.events
        sub.on_event(first)
        sub.on_event(StepsDiscovered(**self.ids, items=self.plan))
        for event in rest:
            sub.on_event(event)
        if ended:
            sub.on_event(RunEnded(**self.ids, occurred_at=END, outcome=outcome))
        sub.close()
        [path] = (out / str(self.ids["run_id"])).rglob("*.stdf")
        return path.read_bytes()


def _payloads(data: bytes, typ: int, sub: int) -> list[bytes]:
    found, offset = [], 0
    while offset < len(data):
        length, rec_typ, rec_sub = struct.unpack_from("<HBB", data, offset)
        if (rec_typ, rec_sub) == (typ, sub):
            found.append(data[offset + 4 : offset + 4 + length])
        offset += 4 + length
    return found


@dataclass
class _Ptr:
    number: int
    test_flg: int
    parm_flg: int
    text: str
    opt_flag: int | None


def _ptrs(data: bytes) -> list[_Ptr]:
    found = []
    for body in _payloads(data, 15, 10):
        number, _head, _site, test_flg, parm_flg, _result = struct.unpack_from("<IBBBBf", body)
        at = 12
        text = body[at + 1 : at + 1 + body[at]].decode("ascii")
        at += 1 + body[at]
        at += 1 + body[at]  # ALARM_ID
        opt_flag = body[at] if at < len(body) else None
        found.append(_Ptr(number, test_flg, parm_flg, text, opt_flag))
    return found


def _part(data: bytes) -> tuple[int, int, int]:
    """PART_FLG, HARD_BIN and SOFT_BIN."""
    [body] = _payloads(data, 5, 20)
    _head, _site, part_flg, _num, hard, soft = struct.unpack_from("<BBBHHH", body)
    return part_flg, hard, soft


def _numbers(data: bytes) -> list[int]:
    return [p.number for p in _ptrs(data)]


@pytest.mark.parametrize(
    ("reading", "value", "flag"),
    [
        ("passed", 1.0, 0),
        ("failed", 1.0, FAILED_BIT),
        ("done", 1.0, NO_VERDICT),
        ("done", None, NO_VERDICT | NO_RESULT),
        ("skipped", 1.0, NOT_EXECUTED | NO_VERDICT),
        (None, None, NOT_EXECUTED | NO_VERDICT | NO_RESULT),
        ("errored", 1.0, NO_RESULT | NO_VERDICT),
        ("aborted", 1.0, NO_RESULT | NO_VERDICT),
        ("terminated", 1.0, NO_RESULT | NO_VERDICT),
        ("failed", None, FAILED_BIT | NO_RESULT),
    ],
)
def test_test_flg(reading: str | None, value: float | None, flag: int, tmp_path: Path):
    run = _Run()
    run.reading("rail", "v_rail", value, reading)
    [ptr] = _ptrs(run.write(tmp_path))
    assert ptr.test_flg == flag


@pytest.mark.parametrize(
    ("outcome", "reading", "part"),
    [
        ("passed", "passed", (0x00, 1, 1)),
        ("passed", "failed", (0x00, 1, 1)),
        ("failed", "failed", (0x08, 0, 0)),
        ("failed", "passed", (0x08, 0, 0)),
        ("done", "done", (0x10, 0, 0)),
        ("errored", "passed", (0x10, 0, 0)),
        ("terminated", "passed", (0x10, 0, 0)),
        ("aborted", "failed", (0x10, 0, 0)),
        ("skipped", "skipped", (0x10, 0, 0)),
        (None, "passed", (0x10, 0, 0)),
    ],
)
def test_part_flag_and_bins_follow_the_run(
    outcome: str | None, reading: str, part: tuple[int, int, int], tmp_path: Path
):
    """A run with no failed reading fails by a plain `assert`; a `done` run can hold a
    value outside its limit."""
    run = _Run()
    run.reading("rail", "v_rail", 9.9, reading, limit_low=3.2, limit_high=3.4)
    assert _part(run.write(tmp_path, outcome)) == part


def test_finish_time_is_the_end_of_the_run(tmp_path: Path):
    run = _Run()
    run.reading("rail", "v_rail")
    data = run.write(tmp_path)
    [mrr] = _payloads(data, 1, 20)
    [mir] = _payloads(data, 1, 10)
    assert struct.unpack_from("<I", mrr)[0] == int(END.timestamp())
    assert struct.unpack_from("<II", mir) == (int(START.timestamp()),) * 2


@pytest.mark.parametrize("derived", [False, True])
def test_a_run_that_never_ended_has_no_finish_time(derived: bool, tmp_path: Path):
    """The end that TesterKit writes for a run whose program is gone is not its end."""
    run = _Run()
    run.reading("rail", "v_rail")
    if derived:
        run.events.append(RunEnded(**run.ids, occurred_at=END, outcome="aborted", derived=True))
    data = run.write(tmp_path, ended=False)
    assert struct.unpack_from("<I", _payloads(data, 1, 20)[0])[0] == 0
    assert _part(data) == (0x10, 0, 0)


@pytest.mark.parametrize("commit", ["a" * 40 + "-dirty", None])
def test_job_rev_is_the_git_commit(commit: str | None, tmp_path: Path):
    run = _Run(git_commit=commit)
    run.reading("rail", "v_rail")
    mir = MIR()
    data = run.write(tmp_path)
    [body] = _payloads(data, 1, 10)
    mir(endian="<", record=struct.pack("<HBB", len(body), 1, 10) + body)
    assert mir.get_value("JOB_REV") == (commit or "")


def test_the_numbers_of_y304_do_not_change(tmp_path: Path):
    """DO NOT UPDATE THESE NUMBERS. A test number has to stay the same in every later
    version: analysis programs match tests across files by it (Y304). A change that makes
    this test fail is a change to the formula, not to the test."""
    run = _Run()
    run.step("rail")
    run.step("rail", sweeps={"vin": [5, 12]})
    run.step("rails", sweeps={"vin": [5]})
    run.reading("rail", "v_rail", step=0)
    run.reading("rail", "v_rail", conditions={"vin": 5}, step=1)
    run.reading("rail", "v_rail", conditions={"vin": 12}, vector=1, step=1)
    for pin in ("VOUT_3V3", "VOUT_5V"):
        run.reading("rails", "voltage", conditions={"vin": 5}, uut_pin=pin)
    data = run.write(tmp_path)
    assert _numbers(data) == [2562127786, 3477078289, 2677992265, 80837118, 4151305408]
    assert [p.text for p in _ptrs(data)][:3] == [
        "rail/v_rail",
        "rail/v_rail vin=5",
        "rail/v_rail vin=12",
    ]


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (5, "5"),
        (5.0, "5"),
        (-0.0, "0"),
        (-1.5, "-1.5"),
        (4.50, "4.5"),
        (2e-3, "0.002"),
        (1e-6, "0.000001"),
        (1e-7, "1e-7"),
        (1.5e-7, "1.5e-7"),
        (333333333.33333329, "333333333.3333333"),
        (1e20, "100000000000000000000"),
        (1e21, "1e+21"),
        (10**30, "1e+30"),
        (2**64, "18446744073709552000"),
        (True, "true"),
        (None, "null"),
        ("5", '"5"'),
        (chr(0xB5) + "A\n" + chr(1), '"' + chr(0xB5) + "A\\n" + chr(92) + 'u0001"'),
        ([1.0, {"b": 1, "a": (2,)}], '[1,{"a":[2],"b":1}]'),
    ],
)
def test_canonical_json(value: Any, text: str):
    assert _canonical_json(value) == text


def test_canonical_json_sorts_names_by_utf16_code_units():
    high, emoji = chr(0xFB33), chr(0x1F600)
    assert _canonical_json({high: 1, emoji: 2}) == f'{{"{emoji}":2,"{high}":1}}'


@pytest.mark.parametrize("value", [float("nan"), float("inf")])
def test_a_sweep_value_without_a_json_form_stops_the_export(value: float, tmp_path: Path):
    run = _Run()
    run.step("rail", sweeps={"load": [value]})
    run.reading("rail", "v_rail", conditions={"load": value})
    with pytest.raises(ValueError, match="rail/v_rail.*export as csv"):
        run.write(tmp_path)


def test_only_what_the_sweep_sets_counts(tmp_path: Path):
    """A step parameter, a configured value and a value configured under a swept name
    leave the number alone."""
    run = _Run()
    run.step("rail", sweeps={"vin": [5]})
    run.reading("rail", "v_rail", conditions={"vin": 5})
    run.reading(
        "rail",
        "v_rail",
        conditions={"vin": 5, "settle": 3},
        seen={"vin": 5.01, "settle": 3, "temp": 25.5},
        attempt=1,
    )
    first, second = _ptrs(run.write(tmp_path))
    assert first.number == second.number
    assert second.text == "rail/v_rail vin=5"


def test_retry_site_position_and_limits_keep_the_number(tmp_path: Path):
    run = _Run()
    run.step("rail", sweeps={"vin": [5]})
    run.reading("rail", "v_rail", outcome="failed", conditions={"vin": 5}, limit_high=0.5)
    run.reading("rail", "v_rail", conditions={"vin": 5}, attempt=1)
    later = _Run(site_index=3)
    later.step("first")
    later.step("rail", sweeps={"vin": [5.0]})
    later.reading("first", "new")
    later.reading("rail", "v_rail", conditions={"vin": 5.0}, limit_low=0.0, limit_high=2.0)
    numbers = _numbers(run.write(tmp_path))
    added = _numbers(later.write(tmp_path))
    assert numbers == [added[1], added[1]]
    assert added[0] != added[1]


def test_readings_pins_and_sweep_values_each_have_a_number(tmp_path: Path):
    run = _Run()
    run.step("rail", sweeps={"vin": [5, 12]})
    run.reading("rail", "v_rail", conditions={"vin": 5})
    run.reading("rail", "i_rail", conditions={"vin": 5})
    run.reading("rail", "v_rail", conditions={"vin": 12}, vector=1)
    run.reading("rail", "v_rail", conditions={"vin": 5}, uut_pin="VOUT")
    assert len(set(_numbers(run.write(tmp_path)))) == 4


def test_a_swept_class_and_a_called_sequence(tmp_path: Path):
    """A test without a sweep of its own takes the class's, a call's container the
    values of its own, and a step in a call the sweeps of both."""
    run = _Run()
    run.step("TestSwept/test_unswept", outer={"temp": [25, 85]})
    run.step("power/rail", sweeps={"vin": [5]}, outer={"site_temp": [1, 2]})
    for index, temp in enumerate((25, 85)):
        run.reading("TestSwept/test_unswept", "v", enclosing={"temp": temp}, outer=index)
        # A fixture of the class reads on the class's own step, which the plan has no entry for.
        run.reading("TestSwept", "ambient", conditions={"temp": temp}, vector=index)
    for index, site_temp in enumerate((1, 2)):
        run.reading(
            "power/rail",
            "v",
            enclosing={"site_temp": site_temp},
            conditions={"site_temp": site_temp, "vin": 5},
            vector=index,
            outer=index,
        )
    ptrs = _ptrs(run.write(tmp_path))
    assert [p.text for p in ptrs] == [
        "TestSwept/test_unswept/v temp=25",
        "TestSwept/ambient temp=25",
        "TestSwept/test_unswept/v temp=85",
        "TestSwept/ambient temp=85",
        "power/rail/v site_temp=1 vin=5",
        "power/rail/v site_temp=2 vin=5",
    ]
    assert len({p.number for p in ptrs}) == 6


def test_a_vector_keeps_the_values_of_the_sweep_around_it(tmp_path: Path):
    """A value that a test configured before its loop is not the sweep's."""
    run = _Run()
    run.step("TestSwept/test_loop", sweeps={"vin": [5]}, outer={"temp": [25]})
    run.reading(
        "TestSwept/test_loop",
        "v",
        enclosing={"temp": 25},
        conditions={"temp": 24.7, "vin": 5},
        outer=0,
    )
    [ptr] = _ptrs(run.write(tmp_path))
    assert ptr.text == "TestSwept/test_loop/v temp=25 vin=5"


def test_two_readings_with_one_number_warn(tmp_path: Path):
    """The two names were found by search: their texts share the first 32 bits."""
    run = _Run()
    for name in ("r48910", "r120856", "r48910"):
        run.reading("rail", name)
    with pytest.warns(UserWarning, match="rail/r48910.*rail/r120856") as caught:
        data = run.write(tmp_path)
    assert len(caught) == 1
    assert _numbers(data) == [4226924022] * 3


def test_a_repeated_reading_does_not_warn(tmp_path: Path):
    run = _Run()
    run.reading("rail", "v_rail")
    run.reading("rail", "v_rail", attempt=1)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        run.write(tmp_path)


@pytest.mark.parametrize(
    ("limits", "opt_flag", "parm_flg"),
    [
        ({"limit_low": 0.0, "limit_high": 2.0}, 0x0E, 0xC0),
        ({"limit_low": 0.0, "limit_high": 2.0, "limit_comparator": "GELT"}, 0x0E, 0x40),
        ({"limit_low": 0.0, "limit_high": 2.0, "limit_comparator": "GTLE"}, 0x0E, 0x80),
        ({"limit_low": 0.0, "limit_high": 2.0, "limit_comparator": "GTLT"}, 0x0E, 0x00),
        ({"limit_low": 0.0, "limit_comparator": "GE"}, 0x8E, 0x40),
        ({"limit_low": 0.0, "limit_comparator": "GT"}, 0x8E, 0x00),
        ({"limit_high": 2.0, "limit_comparator": "LE"}, 0x4E, 0x80),
        ({"limit_high": 2.0, "limit_comparator": "LT"}, 0x4E, 0x00),
        ({"unit": "V"}, 0xCE, 0x00),
        ({"limit_comparator": "EQ", "limit_nominal": 1.0, "unit": "V"}, 0xCE, 0x00),
        ({}, None, 0x00),
    ],
)
def test_limit_bits(limits: dict[str, Any], opt_flag: int | None, parm_flg: int, tmp_path: Path):
    """OPT_FLAG: 0x02 is reserved and set, 0x04 and 0x08 no specification limits, 0x40 and
    0x80 no low and no high limit. PARM_FLG: 0x40 and 0x80, a reading equal to the low or the
    high limit passes."""
    run = _Run()
    run.reading("rail", "v_rail", **limits)
    [ptr] = _ptrs(run.write(tmp_path))
    assert (ptr.opt_flag, ptr.parm_flg) == (opt_flag, parm_flg)


def test_two_steps_with_one_path_keep_their_own_sweeps(tmp_path: Path):
    """Two tests of one name in two files: the later one has no sweep."""
    run = _Run()
    run.step("test_same", sweeps={"vin": [5]})
    run.step("test_same")
    run.reading("test_same", "v", conditions={"vin": 5}, step=0)
    run.reading("test_same", "v", step=1)
    ptrs = _ptrs(run.write(tmp_path))
    assert [p.text for p in ptrs] == ["test_same/v vin=5", "test_same/v"]
    assert ptrs[0].number != ptrs[1].number


def test_two_steps_with_one_path_keep_their_own_values(tmp_path: Path):
    """The values of one do not reach a reading of the other."""
    run = _Run()
    run.step("test_same", sweeps={"vin": [5]})
    run.step("test_same", sweeps={"vin": [12]})
    run.reading("test_same", "v", conditions={"vin": 5}, step=0)
    run.reading("test_same", "v", conditions={"vin": 12}, step=1)
    assert [p.text for p in _ptrs(run.write(tmp_path))] == [
        "test_same/v vin=5",
        "test_same/v vin=12",
    ]


def _three_levels(run: _Run, supplies: list[int], temps_configured: int = 99) -> None:
    """A test in a swept call inside a swept call, which configures a value under the outer
    name before its loop. The step and its vectors hold the inner call's values only."""
    run.step("mid/inner/rail", sweeps={"load": [7]}, outer={"temp": [25, 85], "supply": [1, 2]})
    for index, supply in enumerate(supplies):
        held = {"supply": supply, "load": 7}
        seen = {**held, "temp": temps_configured}
        run.reading(
            "mid/inner/rail",
            "v",
            enclosing={"supply": supply},
            conditions=held,
            seen=seen,
            outer=index,
            vector=index,
        )


def test_an_outer_value_that_the_run_holds_for_no_step_comes_from_the_plan(tmp_path: Path):
    run = _Run()
    _three_levels(run, [1, 2, 1, 2])
    assert [p.text for p in _quietly(run, tmp_path)] == [
        f"mid/inner/rail/v temp={temp} supply={supply} load=7"
        for temp in (25, 85)
        for supply in (1, 2)
    ]


def test_a_plan_row_that_disagrees_with_the_step_is_not_used(tmp_path: Path):
    """The plan's first row has supply 1, the step holds 2."""
    run = _Run()
    _three_levels(run, [2])
    with pytest.warns(UserWarning, match="mid/inner/rail/v.*temp"):
        [ptr] = _ptrs(run.write(tmp_path))
    assert ptr.text == "mid/inner/rail/v supply=2 load=7"


@contextmanager
def _vector(run: _Run, path: str, index: int, attempt: int, **held: Any) -> Iterator[None]:
    run.emit(VectorStarted, path, vector_index=index, vector_retry=attempt, inputs=held)
    yield
    run.emit(VectorEnded, path, vector_index=index, vector_retry=attempt, inputs=held)


def test_a_loop_test_keeps_the_files_sweep_outside_its_loop(tmp_path: Path):
    run = _Run()
    run.step("test_modloop", sweeps={"temp": [25, 85], "vin": [5]})
    for item, temp in enumerate((25, 85)):
        run.emit(StepStarted, "test_modloop")
        with _vector(run, "test_modloop", item, 0, temp=temp):
            run.read("test_modloop", "before", item)
            with _vector(run, "test_modloop", 0, item + 1, temp=temp, vin=5):
                run.read("test_modloop", "v", 0, item + 1)
    ptrs = [p for p in _quietly(run, tmp_path) if p.text.startswith("test_modloop/before")]
    assert [(p.text, p.number) for p in ptrs] == [
        ("test_modloop/before temp=25", 976669200),
        ("test_modloop/before temp=85", 2979742141),
    ]


def test_a_reading_before_a_harness_loop_keeps_the_tests_sweep(tmp_path: Path):
    run = _Run()
    run.step("test_h", sweeps={"vin": [5, 12]})
    for item, vin in enumerate((5, 12)):
        run.emit(StepStarted, "test_h")
        with _vector(run, "test_h", item, 0, vin=vin):
            run.read("test_h", "before", item)
            with _vector(run, "test_h", 0, item + 1, k=1):
                pass
    assert [(p.text, p.number) for p in _quietly(run, tmp_path)] == [
        ("test_h/before vin=5", 323890669),
        ("test_h/before vin=12", 600410753),
    ]


def test_a_loop_inside_a_loop_keeps_the_outer_loops_values(tmp_path: Path):
    run = _Run()
    run.step("test_nested", sweeps={"vin": [1, 2]})
    run.emit(StepStarted, "test_nested")
    for index, vin in enumerate((1, 2)):
        with _vector(run, "test_nested", index, 0, vin=vin):
            run.read("test_nested", "outer", index)
            with _vector(run, "test_nested", 0, index + 1, vin=vin):
                pass
    assert [(p.text, p.number) for p in _quietly(run, tmp_path)] == [
        ("test_nested/outer vin=1", 512169723),
        ("test_nested/outer vin=2", 346530101),
    ]


def test_a_swept_input_with_no_value_warns_and_the_file_is_written(tmp_path: Path):
    run = _Run()
    run.step("rail", sweeps={"vin": [5]})
    run.reading("rail", "v_rail", conditions={})
    with pytest.warns(UserWarning, match="rail/v_rail.*vin"):
        [ptr] = _ptrs(run.write(tmp_path))
    assert ptr.text == "rail/v_rail"


def test_the_values_of_a_vector_are_those_of_its_attempt(tmp_path: Path):
    """Two vectors with one number differ in their attempt only, as a reading before a
    loop and the loop's first vector do."""
    run = _Run()
    run.step("rail", sweeps={"vin": [5, 12]})
    run.reading("rail", "v_rail", conditions={"vin": 5})
    run.reading("rail", "v_rail", conditions={"vin": 12}, attempt=1)
    assert [p.text for p in _ptrs(run.write(tmp_path))] == [
        "rail/v_rail vin=5",
        "rail/v_rail vin=12",
    ]


@pytest.mark.parametrize(
    ("value", "limits", "parm_flg"),
    [
        (3.0, {"limit_low": 0.0, "limit_high": 2.0}, 0xC8),
        (-1.0, {"limit_low": 0.0, "limit_high": 2.0}, 0xD0),
        (2.0, {"limit_low": 0.0, "limit_high": 2.0, "limit_comparator": "GELT"}, 0x40),
        (0.0, {"limit_low": 0.0, "limit_high": 2.0, "limit_comparator": "GTLE"}, 0x80),
        (3.0, {"limit_high": 2.0, "limit_comparator": "LE"}, 0x88),
        (-1.0, {"limit_low": 0.0, "limit_comparator": "GE"}, 0x50),
        (-1.0, {"limit_low": 0.0, "limit_high": 2.0, "limit_comparator": "LE"}, 0x80),
        (3.0, {"limit_low": 0.0, "limit_high": 2.0, "limit_comparator": "GE"}, 0x40),
        (None, {"limit_low": 0.0, "limit_high": 2.0}, 0xC0),
    ],
)
def test_parm_flg_says_which_limit_a_value_is_beyond(
    value: float | None, limits: dict[str, Any], parm_flg: int, tmp_path: Path
):
    """0x08: above the high limit. 0x10: below the low limit. Equal is neither."""
    run = _Run()
    run.reading("rail", "v_rail", value, "failed", **limits)
    [ptr] = _ptrs(run.write(tmp_path))
    assert ptr.parm_flg == parm_flg


@pytest.mark.parametrize("outcome", ["skipped", None])
def test_a_reading_that_did_not_run_has_no_parm_flg(outcome: str | None, tmp_path: Path):
    run = _Run()
    run.reading("rail", "v_rail", 3.0, outcome, limit_low=0.0, limit_high=2.0)
    [ptr] = _ptrs(run.write(tmp_path))
    assert ptr.parm_flg == 0


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_a_reading_that_is_no_number_has_no_valid_result(value: float, tmp_path: Path):
    run = _Run()
    run.reading("rail", "v_rail", value, "failed", limit_low=0.0, limit_high=2.0)
    [ptr] = _ptrs(run.write(tmp_path))
    assert (ptr.test_flg, ptr.parm_flg) == (FAILED_BIT | NO_RESULT, 0xC0)


@pytest.mark.parametrize(
    ("value", "limits"), [(1e39, {}), (1.0, {"limit_high": 1e39}), (1.0, {"limit_low": -1e39})]
)
def test_a_number_too_large_for_stdf_names_the_reading(
    value: float, limits: dict[str, Any], tmp_path: Path
):
    run = _Run()
    run.reading("rail", "v_rail", value, **limits)
    with pytest.raises(StdfSubscriber.write_errors, match="rail/v_rail.*export as csv"):
        run.write(tmp_path)


def _quietly(run: _Run, out: Path) -> list[_Ptr]:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        return _ptrs(run.write(out))


@pytest.mark.parametrize("values", [{}, {"variant": "a"}])
def test_a_reading_outside_the_loop_takes_no_value_of_the_tests_own_sweep(
    values: dict[str, Any], tmp_path: Path
):
    """Also when the test configured a value under the swept name."""
    run = _Run()
    run.step("rail", sweeps={"vin": [5]})
    if values:
        run.looping_test(values, [5], vin=99)
    else:
        run.emit(StepStarted, "rail")
        run.read("rail", "before", None, vin=99)
    ptrs = _quietly(run, tmp_path)
    assert ptrs[0].text == "rail/before"
    assert [p.text for p in ptrs if "/after" in p.text] == (["rail/after"] if values else [])


def test_a_missing_value_of_a_sweep_around_the_step_still_warns(tmp_path: Path):
    run = _Run()
    run.step("rail", sweeps={"vin": [5]}, outer={"temp": [25]})
    run.emit(StepStarted, "rail")
    run.read("rail", "before", None)
    with pytest.warns(UserWarning, match="rail/before.*temp"):
        run.write(tmp_path)


def test_build_ptr_threads_site_num_for_multi_site():
    """A multi-site worker's site_index flows straight into PTR SITE_NUM."""
    run = _Run()
    run.reading("step", "meas")
    measured = run.events[-1]
    ptr = PTR()
    ptr(endian="<", record=_build_ptr(1, 3, "step/meas", measured))
    assert ptr.get_value("SITE_NUM") == 3


# ── The values of a fixture's params and of pytest_generate_tests ────


def test_a_fixtures_param_counts_as_a_sweep_value_does(tmp_path: Path):
    """The plan holds it under ``stdf_values``. 3477078289 is the documented number of
    ``["rail","v_rail",null,{"vin":5}]``; DO NOT UPDATE THESE NUMBERS."""
    run = _Run()
    run.step("rail", stdf_values={"vin": [5, 12]})
    for index, vin in enumerate((5, 12)):
        run.reading("rail", "v_rail", conditions={"vin": vin}, vector=index)
    assert [(p.text, p.number) for p in _quietly(run, tmp_path)] == [
        ("rail/v_rail vin=5", 3477078289),
        ("rail/v_rail vin=12", 2677992265),
    ]


def _not_counted(name: str) -> str:
    return (
        f"the value of {name} isn't a number, text, true or false, so the STDF test number "
        f"doesn't count it; readings that differ only in {name} share one number"
    )


def _not_counted_sweep(name: str) -> str:
    return _not_counted(name).replace(
        "isn't a number, text, true or false",
        "is or holds something other than a number, text, true, false or None",
    )


def test_an_object_is_left_out_and_warns_once(tmp_path: Path):
    run = _Run()
    run.step("rail", stdf_values={"psu": [5], "dut": []})
    values = [(5, "<Dut 1>"), ("<Supply 1>", "<Dut 2>"), ("<Supply 2>", "<Dut 3>")]
    for index, (psu, dut) in enumerate(values):
        for name in ("v_rail", "i_rail"):
            run.reading("rail", name, conditions={"psu": psu, "dut": dut}, vector=index)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        ptrs = _ptrs(run.write(tmp_path))
    assert [str(w.message) for w in caught] == [
        f"rail/v_rail: {_not_counted(name)}" for name in ("dut", "psu")
    ]
    assert [p.text for p in ptrs if "v_rail" in p.text] == [
        "rail/v_rail psu=5",
        "rail/v_rail",
        "rail/v_rail",
    ]
    assert ptrs[0].number != ptrs[2].number == ptrs[4].number


@pytest.mark.parametrize(("planned", "held"), [(1, True), (True, 1)])
def test_true_and_1_are_not_the_same_value(planned: Any, held: Any, tmp_path: Path):
    run = _Run()
    run.step("rail", stdf_values={"on": [planned]})
    run.reading("rail", "v_rail", conditions={"on": held})
    with pytest.warns(UserWarning, match="the value of on isn't"):
        [ptr] = _ptrs(run.write(tmp_path))
    assert ptr.text == "rail/v_rail"


def test_what_counts_as_a_simple_value():
    np = pytest.importorskip("numpy")
    simple = [True, 1, 1.5, float("nan"), "a", np.float32(1), np.bool_(True), np.str_("a")]
    other = [None, [1], (1,), {"a": 1}, object(), b"a", np.zeros(2), np.timedelta64(1, "s")]
    assert [is_simple(v) for v in simple] == [True] * len(simple)
    assert [is_simple(v) for v in other] == [False] * len(other)


def test_a_param_that_is_nan_matches_the_plan(tmp_path: Path):
    """It counts, and NaN has no test number: the export stops and says so."""
    run = _Run()
    run.step("rail", stdf_values={"x": [float("nan")]})
    run.reading("rail", "v_rail", conditions={"x": float("nan")})
    with pytest.raises(ValueError, match="no test number"):
        _quietly(run, tmp_path)


def test_a_param_that_the_run_holds_no_value_of_warns(tmp_path: Path):
    run = _Run()
    run.step("rail", stdf_values={"psu": [5]})
    run.reading("rail", "v_rail", conditions={})
    with pytest.warns(UserWarning) as caught:
        [ptr] = _ptrs(run.write(tmp_path))
    assert [str(w.message) for w in caught] == [
        "rail/v_rail: the run holds no value of the input psu, so the STDF test number "
        "doesn't count it"
    ]
    assert ptr.text == "rail/v_rail"


def test_params_come_between_the_sweeps_around_the_step_and_its_own(tmp_path: Path):
    run = _Run()
    run.step("TestA/test_a", sweeps={"vin": [5]}, outer={"temp": [25]}, stdf_values={"load": [1]})
    run.reading(
        "TestA/test_a",
        "v",
        enclosing={"temp": 25},
        conditions={"load": 1, "vin": 5, "temp": 25},
        outer=0,
    )
    assert [p.text for p in _quietly(run, tmp_path)] == ["TestA/test_a/v temp=25 load=1 vin=5"]


def test_a_loop_takes_a_param_from_before_the_test_ran(tmp_path: Path):
    """Also when the test configured a value under its name, before or inside the loop."""
    run = _Run()
    run.step("rail", sweeps={"vin": [1, 2]}, stdf_values={"psu": [3]})
    run.looping_test({"psu": 3}, [1, 2], psu=99)
    assert [p.text for p in _quietly(run, tmp_path)] == [
        "rail/before psu=3",
        "rail/v psu=3 vin=1",
        "rail/v psu=3 vin=2",
        "rail/after psu=3",
    ]


PARAMS_PROJECT = """
import pytest


class Supply:
    pass


@pytest.fixture(params=[5, 12])
def vin(request):
    return request.param


@pytest.fixture(params=[5, None, Supply()], ids=["five", "none", "object"])
def psu(request):
    return request.param


@pytest.fixture(params=[7])
def _hidden(request):
    return request.param


def pytest_generate_tests(metafunc):
    if "load" in metafunc.fixturenames:
        metafunc.parametrize("load", [1, 2])


def test_rail(vin, verify):
    verify("v_rail", 3.3, limit={"low": 3.0, "high": 3.6})


def test_psu(psu, verify):
    verify("v_rail", 3.3, limit={"low": 3.0, "high": 3.6})


SHARED = {"reads": 0}


@pytest.fixture(params=[SHARED])
def cfg(request):
    return request.param


def test_cfg(vin, cfg, verify):
    cfg["reads"] += 1
    verify("v_rail", 3.3, limit={"low": 3.0, "high": 3.6})


def test_load(load, verify):
    verify("v_rail", 3.3, limit={"low": 3.0, "high": 3.6})


def test_hidden(_hidden, verify):
    verify("v_rail", 3.3, limit={"low": 3.0, "high": 3.6})


@pytest.mark.testerkit_sweeps([{"load_a": [1, 2]}])
def test_loop(vin, vectors, context, verify):
    context.configure("vin", 99)
    for _ in vectors:
        context.configure("vin", 98)
        verify("v_rail", 3.3, limit={"low": 3.0, "high": 3.6})


attempts = []


@pytest.mark.testerkit_retry(max_retries=1)
def test_retry(vin, verify):
    attempts.append(vin)
    verify("v_rail", 9.9 if attempts.count(vin) == 1 else 3.3, limit={"low": 3.0, "high": 3.6})
"""


def _stdf_of_a_run(
    pytester: pytest.Pytester, out: Path, *args: str
) -> tuple[list[_Ptr], list[_Ptr], list[str]]:
    """Run the project, with an STDF output during the run, and export the saved run too:
    the records of each, and what the export warned about test numbers."""
    session_id = str(uuid4())
    opened = EventLog.__init__

    def with_output(log: EventLog, *a: Any, **kw: Any) -> None:
        opened(log, *a, **kw)
        log.add_subscriber(StdfSubscriber(out / "live"))

    with pytest.MonkeyPatch.context() as patch, warnings.catch_warnings():
        warnings.simplefilter("ignore")
        patch.setenv("_TESTERKIT_SESSION_ID", session_id)
        patch.setattr(EventLog, "__init__", with_output)
        run_pytest(pytester, f"--uut-serial-number={uuid4().hex}", *args).stdout.fnmatch_lines(
            "*passed*"
        )
    events, _ = _read_events_by_id(session_id, str(resolve_data_dir()))
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        replay_to_subscriber(StdfSubscriber(out / "saved"), events)
    [live], [saved] = (list((out / name).rglob("*.stdf")) for name in ("live", "saved"))
    warned = [str(w.message) for w in caught if "STDF test number" in str(w.message)]
    return _ptrs(live.read_bytes()), _ptrs(saved.read_bytes()), warned


def test_params_of_a_real_run(pytester: pytest.Pytester, tmp_path: Path):
    pytester.makeini(INI)
    pytester.makepyfile(test_params=PARAMS_PROJECT)
    live, saved, warned = _stdf_of_a_run(pytester, tmp_path / "all")
    assert live == saved
    assert warned == [
        f"test_psu/v_rail: {_not_counted('psu')}",
        f"test_cfg/v_rail: {_not_counted('cfg')}",
    ]
    texts = [p.text.replace("/v_rail", "") for p in saved]
    assert sorted(set(texts)) == [
        "test_cfg vin=12",
        "test_cfg vin=5",
        "test_hidden",
        "test_load load=1",
        "test_load load=2",
        "test_loop vin=12 load_a=1",
        "test_loop vin=12 load_a=2",
        "test_loop vin=5 load_a=1",
        "test_loop vin=5 load_a=2",
        "test_psu",
        "test_psu psu=5",
        "test_rail vin=12",
        "test_rail vin=5",
        "test_retry vin=12",
        "test_retry vin=5",
    ]
    # The retried test has two records for each value, with one number.
    assert texts.count("test_retry vin=5") == 2
    assert len({p.number for p in saved}) == len(set(texts))
    numbers = {p.text: p.number for p in saved}
    assert numbers["test_rail/v_rail vin=5"] == stdf_test_number(
        "test_rail", "v_rail", None, {"vin": 5}
    )

    _, alone, _ = _stdf_of_a_run(pytester, tmp_path / "one", "-k", "test_rail and 12")
    assert [(p.text, p.number) for p in alone] == [
        ("test_rail/v_rail vin=12", numbers["test_rail/v_rail vin=12"])
    ]
    # A test that changes a dictionary from ``params`` changes no number.
    _, alone, _ = _stdf_of_a_run(pytester, tmp_path / "cfg", "-k", "test_cfg and 12")
    assert [(p.text, p.number) for p in alone] == [
        ("test_cfg/v_rail vin=12", numbers["test_cfg/v_rail vin=12"])
    ]


# ── Objects in a sweep ───────────────────────────────────────────────


def test_what_a_sweep_value_keeps():
    np = pytest.importorskip("numpy")
    circular: list[Any] = []
    circular.append(circular)
    shared = [1]
    kept = [True, None, 1.5, "a", np.int64(1), np.bool_(True), [1, (2, None)], {"a": [1]}]
    kept += [{1: "a", 2.5: "b", np.int64(3): "c"}, [shared, shared], float("nan")]
    other = [object(), b"a", bytearray(b"a"), circular, np.zeros(2), {1}, {(1, 2): 1}]
    other += [{None: 1}, {object(): 1}, [1, object()], {"a": [b""]}, START]
    assert [keeps_value(v) for v in kept] == [True] * len(kept)
    assert [keeps_value(v) for v in other] == [False] * len(other)


def test_a_mixed_sweep_keeps_the_numbers_of_its_values(tmp_path: Path):
    """3477078289 is the documented number of ``vin=5``: DO NOT UPDATE."""
    run = _Run()
    run.step("rail", sweeps={"vin": [5, "<Obj>"]}, stdf_values={"vin": [5]})
    for index, vin in enumerate((5, "<Obj>")):
        run.reading("rail", "v_rail", conditions={"vin": vin}, vector=index)
    with pytest.warns(UserWarning) as caught:
        ptrs = _ptrs(run.write(tmp_path))
    assert [str(w.message) for w in caught] == [f"rail/v_rail: {_not_counted_sweep('vin')}"]
    assert [p.text for p in ptrs] == ["rail/v_rail vin=5", "rail/v_rail"]
    assert ptrs[0].number == 3477078289


def test_a_reading_of_a_swept_class_leaves_an_object_out(tmp_path: Path):
    run = _Run()
    run.step("TestA/test_a", outer={"dut": ["<Dut 1>"], "vin": [5]}, stdf_values={"dut": []})
    run.reading("TestA", "v", enclosing={"dut": "<Dut 1>", "vin": 5}, outer=0)
    with pytest.warns(UserWarning, match="the value of dut is or holds"):
        [ptr] = _ptrs(run.write(tmp_path))
    assert ptr.text == "TestA/v vin=5"


OBJECTS_PROJECT = """
import pytest


class Obj:
    pass


@pytest.mark.testerkit_sweeps([{"dut": [5, Obj()]}])
def test_marks(dut, verify):
    verify("v_rail", 3.3, limit={"low": 3.0, "high": 3.6})


@pytest.mark.parametrize("dut", [5, Obj()])
def test_step(dut, verify, vin=0):
    verify("v_rail", 3.3, limit={"low": 3.0, "high": 3.6})


@pytest.mark.parametrize("raw", [b"a", [1, Obj()], pytest.param(Obj(), id="obj"), [1, 2]])
def test_param(raw, verify):
    verify("v_rail", 3.3, limit={"low": 3.0, "high": 3.6})


@pytest.mark.parametrize("cfg,n", [(b"x", 1), (b"y", 2)])
def test_loop(vectors, verify):
    for _ in vectors:
        verify("v_rail", 3.3, limit={"low": 3.0, "high": 3.6})


@pytest.mark.testerkit_sweeps([{"site": [Obj()]}])
class TestSwept:
    def test_a(self, site, verify):
        verify("v_rail", 3.3, limit={"low": 3.0, "high": 3.6})
"""

OBJECTS_TEXTS = [
    "TestSwept/test_a",
    "test_loop n=1",
    "test_loop n=2",
    "test_marks",
    "test_marks dut=5",
    "test_param",
    "test_param raw=[1, 2]",
    "test_step",
    "test_step dut=5",
]


def test_objects_in_the_sweeps_of_a_real_run(pytester: pytest.Pytester, tmp_path: Path):
    pytester.makeini(INI)
    pytester.makepyfile(test_objects=OBJECTS_PROJECT)
    live, saved, warned = _stdf_of_a_run(pytester, tmp_path / "all")
    assert live == saved
    assert sorted({p.text.replace("/v_rail", "") for p in saved}) == OBJECTS_TEXTS
    assert sorted(warned) == sorted(
        f"{step}/v_rail: {_not_counted_sweep(name)}"
        for step, name in [
            ("test_marks", "dut"),
            ("test_step", "dut"),
            ("test_param", "raw"),
            ("test_loop", "cfg"),
            ("TestSwept/test_a", "site"),
        ]
    )
    numbers = {p.text: p.number for p in saved}
    _, alone, _ = _stdf_of_a_run(pytester, tmp_path / "one", "-k", "test_marks and 5")
    assert [(p.text, p.number) for p in alone] == [
        ("test_marks/v_rail dut=5", numbers["test_marks/v_rail dut=5"])
    ]


def test_objects_in_the_sweeps_of_a_sequence_step(pytester: pytest.Pytester, tmp_path: Path):
    pytester.makeini(INI)
    pytester.makepyfile(test_objects=OBJECTS_PROJECT)
    sequences = pytester.path / "sequences"
    sequences.mkdir()
    (sequences / "s.yaml").write_text(
        "steps:\n- name: marks\n  test: test_objects.py::test_step\n  sweeps:\n  - {vin: [1]}\n"
    )
    _, saved, warned = _stdf_of_a_run(pytester, tmp_path, "--sequence=s")
    assert sorted({p.text for p in saved}) == ["marks/v_rail dut=5 vin=1", "marks/v_rail vin=1"]
    assert warned == [f"marks/v_rail: {_not_counted_sweep('dut')}"]


# ── Characters outside ASCII ─────────────────────────────────────────


_TEXT_FIELDS = (
    "LOT_ID PART_TYP NODE_NAM JOB_NAM OPER_NAM TEST_COD JOB_REV TEST_TXT UNITS PART_ID"
).split()


def _written(run: _Run, out: Path) -> tuple[dict[str, Any], list[str]]:
    """The text fields of the file, the last PTR's included, and what was warned."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        run.write(out)
    [path] = out.rglob("*.stdf")
    fields = {
        name: record.get_value(name)
        for record in _read_records(path)
        for name in _TEXT_FIELDS
        if name in record.fields
    }
    return fields, [str(w.message) for w in caught]


@pytest.mark.parametrize(
    ("unit", "written"),
    [
        ("\N{MICRO SIGN}V", "uV"),
        ("\N{GREEK SMALL LETTER MU}A", "uA"),
        ("\N{OHM SIGN}", "ohm"),
        ("k\N{GREEK CAPITAL LETTER OMEGA}", "kohm"),
        ("°C", "degC"),
        ("°F", "degF"),
        ("°", "deg"),
        ("\N{DEGREE CELSIUS}", "degC"),
        ("\N{DEGREE FAHRENHEIT}", "degF"),
        ("m/s\N{SUPERSCRIPT TWO}", "m/s<U+00B2>"),
    ],
)
def test_a_unit_has_its_ascii_spelling(unit: str, written: str, tmp_path: Path):
    run = _Run()
    run.reading("rail", "v", unit=unit)
    fields, warned = _written(run, tmp_path)
    assert fields["UNITS"] == written
    assert warned == [
        f"STDF text is ASCII, at most 255 characters: {unit!r} is written as {written!r}"
    ]


def test_no_two_known_units_have_one_spelling():
    names = get_names_and_units()
    prefixed = [
        prefix + symbol
        for symbol, unit in names.units.items()
        for prefix in ("", *(SI_PREFIX_EXPONENTS if unit.si_prefix else ()))
    ]
    written = [_stdf_text(u, _UNIT_SPELLINGS) for u in prefixed]
    assert written == prefixed  # every shipped symbol is ASCII
    assert len(set(written)) == len(written)


def test_every_text_field_keeps_every_character(tmp_path: Path):
    run = _Run()
    run.events[0] = RunStarted(
        **run.ids,
        occurred_at=START,
        uut_serial_number="SN-µ1",
        uut_lot_number="Löt",
        uut_part_number="PΩ",
        station_definition="bänk",
        project_name="pr\N{GRINNING FACE}j",
        operator_id="José",
        test_phase="é",
        git_commit="éc0",
    )
    run.step("rail", sweeps={"at": ["µ"]})
    run.reading("rail", "café_out", conditions={"at": "µ"})
    fields, [warned] = _written(run, tmp_path)
    assert fields == {
        "PART_ID": "SN-<U+00B5>1",
        "UNITS": "",
        "LOT_ID": "L<U+00F6>t",
        "PART_TYP": "P<U+03A9>",
        "NODE_NAM": "b<U+00E4>nk",
        "JOB_NAM": "pr<U+1F600>j",
        "OPER_NAM": "Jos<U+00E9>",
        "TEST_COD": "<U+00E9>",
        "JOB_REV": "<U+00E9>c0",
        "TEST_TXT": "rail/caf<U+00E9>_out at=<U+00B5>",
    }
    assert "'SN-µ1' is written as 'SN-<U+00B5>1'" in warned


def test_the_number_is_that_of_the_text_as_it_was(tmp_path: Path):
    run = _Run()
    run.step("rail", sweeps={"at": ["µ"]})
    run.reading("rail", "v", conditions={"at": "µ"})
    with pytest.warns(UserWarning, match="STDF text"):
        assert _numbers(run.write(tmp_path)) == [stdf_test_number("rail", "v", None, {"at": "µ"})]


def test_two_texts_never_become_one():
    texts = ["µ", "<U+00B5>", "<U+003C>U+00B5>", chr(0x10B5) + "1", chr(0x10B51)]
    texts += ["<µ", "a<U"]
    assert len({_stdf_text(t) for t in texts}) == len(texts)
    assert _stdf_text("<U+00B5>") == "<U+003C>U+00B5>"
    assert _stdf_text("a < b") == "a < b"


@pytest.mark.parametrize(
    ("text", "written"),
    [
        ("a" * 300, "a" * 255),
        ("a" * 248 + "µb", "a" * 248),
        ("a" * 247 + "µb", "a" * 247 + "<U+00B5>"),
        ("a" * 250 + "<U+", "a" * 250),
    ],
    ids=["long", "before-a-code", "after-a-code", "before-an-escape"],
)
def test_text_is_cut_before_a_code_never_in_it(text: str, written: str):
    assert _stdf_text(text) == written


def test_control_characters_inside_a_text_are_written_as_before():
    assert _stdf_text("a\tb\nc\x01d") == "a\tb\nc\x01d"


@pytest.mark.parametrize(
    ("text", "written"),
    [
        ("A1 ", "A1<U+0020>"),
        (" A1", "<U+0020>A1"),
        ("\tA \t 1\r\n", "<U+0009>A \t 1<U+000D><U+000A>"),
        ("\x1cA\x1d\x1e\x1f", "<U+001C>A<U+001D><U+001E><U+001F>"),
        (" ", "<U+0020>"),
    ],
)
def test_the_ends_of_a_text_are_written_as_codes(text: str, written: str, tmp_path: Path):
    """The library removes them, and ``A1 `` and ``A1`` would be one serial number."""
    run = _Run()
    run.events[0] = RunStarted(**run.ids, occurred_at=START, uut_serial_number=text)
    fields, warned = _written(run, tmp_path)
    assert fields["PART_ID"] == written
    assert f"{text!r} is written as {written!r}" in "".join(warned)


def test_the_ends_of_a_unit_are_removed(tmp_path: Path):
    run = _Run()
    run.reading("rail", "v", unit=" V\t")
    fields, warned = _written(run, tmp_path)
    assert (fields["UNITS"], warned) == ("V", [])


def test_a_written_unit_is_a_unit_of_testerkits_own_list():
    names = get_names_and_units()
    for text in (
        "\N{OHM SIGN}",
        "k\N{OHM SIGN}",
        "M\N{GREEK CAPITAL LETTER OMEGA}",
        "\N{MICRO SIGN}V",
    ):
        # The list knows the ohm sign as the Greek letter that Unicode makes of it.
        symbol = resolve_unit(unicodedata.normalize("NFC", text), names).symbol
        assert _stdf_text(text, _UNIT_SPELLINGS) == symbol, text


def test_the_warning_names_serial_lot_and_part_first(tmp_path: Path):
    run = _Run()
    run.events[0] = RunStarted(
        **run.ids,
        occurred_at=START,
        uut_serial_number="s\N{MICRO SIGN}",
        uut_lot_number="l\N{MICRO SIGN}",
        uut_part_number="p\N{MICRO SIGN}",
        station_definition="b\N{MICRO SIGN}",
    )
    for index in range(12):
        run.reading("rail", f"r{index}\N{MICRO SIGN}", vector=index)
    _, [warned] = _written(run, tmp_path)
    named = [part.split(" is written as ")[0] for part in warned.split(": ", 1)[1].split("; ")]
    assert named[:4] == [repr(f"{c}\N{MICRO SIGN}") for c in "slpb"]
    assert warned.count("is written as") == 13
    assert warned.endswith("; and 3 more")


def test_one_warning_names_ten_texts_and_counts_the_rest(tmp_path: Path):
    run = _Run()
    for index in range(12):
        run.reading("rail", f"é{index}", vector=index)
    _, [warned] = _written(run, tmp_path)
    assert warned.count("is written as") == 10
    assert warned.endswith("; and 2 more")


def test_ascii_text_does_not_warn(tmp_path: Path):
    run = _Run()
    run.reading("rail", "v", unit="uV")
    assert _written(run, tmp_path)[1] == []


# ── What the test gets is what counts ────────────────────────────────


def _number(step: str, value: Any, name: str = "v") -> int:
    return stdf_test_number(step, "v_rail", None, {name: value})


def _by_step(ptrs: list[_Ptr]) -> dict[str, list[int]]:
    found: dict[str, list[int]] = {}
    for p in ptrs:
        found.setdefault(p.text.split("/v_rail")[0], []).append(p.number)
    return {step: sorted(numbers) for step, numbers in found.items()}


def test_what_a_mock_keeps():
    for mock in (Mock(), MagicMock(), Mock(spec=int), MagicMock(spec=list), MagicMock(spec=dict)):
        assert not is_simple(mock), mock
        assert not keeps_value(mock), mock


SPELLINGS_PROJECT = """
from unittest.mock import MagicMock, Mock

import pytest


class Obj:
    pass


LIMIT = {"low": 3.0, "high": 3.6}


@pytest.mark.parametrize("v", [5, MagicMock(), Mock()])
def test_mock(v, verify):
    verify("v_rail", 3.3, limit=LIMIT)


@pytest.mark.testerkit_sweeps([{"v": [5, MagicMock()]}])
def test_mock_sweep(v, verify):
    verify("v_rail", 3.3, limit=LIMIT)


@pytest.mark.parametrize(["v"], [(5,), (6,), (Obj(),)])
def test_name_list(v, verify):
    verify("v_rail", 3.3, limit=LIMIT)


@pytest.mark.parametrize(("v",), [[5], [Obj()]])
def test_name_tuple(v, verify):
    verify("v_rail", 3.3, limit=LIMIT)


@pytest.mark.parametrize("v,", [(5,), (Obj(),)])
def test_name_comma(v, verify):
    verify("v_rail", 3.3, limit=LIMIT)


@pytest.mark.parametrize("v,w", [(5, 1), [6, Obj()], pytest.param(Obj(), 2, id="both")])
def test_two_names(v, w, verify):
    verify("v_rail", 3.3, limit=LIMIT)


@pytest.mark.parametrize(
    "v",
    [
        pytest.param(5, id="five", marks=pytest.mark.filterwarnings("default")),
        pytest.param(Obj(), id="obj"),
    ],
)
def test_param(v, verify):
    verify("v_rail", 3.3, limit=LIMIT)


@pytest.mark.parametrize(["v"], [pytest.param(5, id="five"), pytest.param(Obj())])
def test_param_list(v, verify):
    verify("v_rail", 3.3, limit=LIMIT)


@pytest.mark.parametrize("v", [{"value": 5}, Obj()])
def test_dict_stays_a_dict(v, verify):
    verify("v_rail", 3.3, limit=LIMIT)


@pytest.mark.testerkit_sweeps([{"v": [{"value": 5, "id": "five"}, {"value": Obj()}]}])
def test_value_id(v, verify):
    verify("v_rail", 3.3, limit=LIMIT)


@pytest.mark.testerkit_sweeps([{"v": [{"value": 5}, 6]}])
class TestValueId:
    def test_a(self, v, verify):
        verify("v_rail", 3.3, limit=LIMIT)
"""


def test_every_spelling_counts_the_value_the_test_gets(pytester: pytest.Pytester, tmp_path: Path):
    pytester.makeini(INI)
    pytester.makepyfile(test_spellings=SPELLINGS_PROJECT)
    live, saved, _ = _stdf_of_a_run(pytester, tmp_path)
    assert live == saved
    found = _by_step(saved)

    def numbers(step: str, *values: Any, without: int = 1) -> list[int]:
        """Those of *values*, and *without* readings whose value doesn't count."""
        none = stdf_test_number(step, "v_rail", None, {})
        return sorted([*(_number(step, v) for v in values), *[none] * without])

    expected = {
        "test_mock": numbers("test_mock", 5, without=2),
        "test_mock_sweep": numbers("test_mock_sweep", 5),
        "test_name_list": numbers("test_name_list", 5, 6),
        "test_name_tuple": numbers("test_name_tuple", 5),
        "test_name_comma": numbers("test_name_comma", 5),
        "test_param": numbers("test_param", 5),
        "test_param_list": numbers("test_param_list", 5),
        "test_dict_stays_a_dict": numbers("test_dict_stays_a_dict", {"value": 5}),
        "test_value_id": numbers("test_value_id", 5),
        "TestValueId/test_a": numbers("TestValueId/test_a", 5, 6, without=0),
    }
    assert {step: found[step] for step in expected} == expected
    assert found["test_two_names"] == sorted(
        stdf_test_number("test_two_names", "v_rail", None, values)
        for values in ({"v": 5, "w": 1}, {"v": 6}, {"w": 2})
    )


LOOPS_PROJECT = """
import pytest

LIMIT = {{"low": 3.0, "high": 3.6}}


@pytest.mark.parametrize("v", [5, pytest.param(6, id="six"){obj}])
def test_name(vectors, verify):
    for _ in vectors:
        verify("v_rail", 3.3, limit=LIMIT)


@pytest.mark.parametrize(["v"], [(5,), (6,){row}])
def test_list(vectors, verify):
    for _ in vectors:
        verify("v_rail", 3.3, limit=LIMIT)


@pytest.mark.testerkit_sweeps([{{"v": [5, 6{obj}]}}])
def test_sweep(vectors, verify):
    for _ in vectors:
        verify("v_rail", 3.3, limit=LIMIT)
"""


def test_an_object_beside_a_value_in_a_vectors_loop_keeps_its_number(
    pytester: pytest.Pytester, tmp_path: Path
):
    """A plain object stops a ``vectors`` loop, so bytes stand for one."""
    pytester.makeini(INI)
    pytester.makepyfile(test_loops=LOOPS_PROJECT.format(obj="", row=""))
    _, alone, _ = _stdf_of_a_run(pytester, tmp_path / "without")
    pytester.makepyfile(test_loops=LOOPS_PROJECT.format(obj=', b"x"', row=', (b"x",)'))
    live, beside, _ = _stdf_of_a_run(pytester, tmp_path / "beside")
    assert live == beside
    kept = [(p.text, p.number) for p in beside if " v=" in p.text]
    assert kept == [(p.text, p.number) for p in alone]
    assert len(beside) == len(alone) + 3


BYTES_PROJECT = """
import pytest


@pytest.mark.parametrize("v", [b"ab", "<bytes:2>"])
def test_bytes(vectors, verify):
    for _ in vectors:
        verify("v_rail", 3.3, limit={"low": 3.0, "high": 3.6})
"""


def test_bytes_beside_the_text_they_are_listed_as_do_not_get_its_number(
    pytester: pytest.Pytester, tmp_path: Path
):
    pytester.makeini(INI)
    pytester.makepyfile(test_bytes=BYTES_PROJECT)
    live, saved, warned = _stdf_of_a_run(pytester, tmp_path)
    assert live == saved
    assert warned == [f"test_bytes/v_rail: {_not_counted_sweep('v')}"]
    none = stdf_test_number("test_bytes", "v_rail", None, {})
    assert [p.number for p in saved] == [none, _number("test_bytes", "<bytes:2>")]


ONE_AND_TRUE_PROJECT = """
import pytest


@pytest.mark.testerkit_sweeps([{"v": [1, True, 1.0, "1"]}])
class TestSwept:
    def test_a(self, v, verify):
        verify("v_rail", 3.3, limit={"low": 3.0, "high": 3.6})
"""


def test_1_and_true_in_a_class_sweep_have_the_numbers_they_have_alone(
    pytester: pytest.Pytester, tmp_path: Path
):
    pytester.makeini(INI)
    pytester.makepyfile(test_one=ONE_AND_TRUE_PROJECT)
    live, saved, _ = _stdf_of_a_run(pytester, tmp_path / "all")
    assert live == saved
    step = "TestSwept/test_a"
    expected = [_number(step, v) for v in (1, True, 1.0, "1")]
    assert [p.number for p in saved] == expected
    for index, chosen in enumerate(("1_0", "True", "1.0", "1_1")):
        node = f"test_one.py::TestSwept::test_a[{chosen}]"
        _, alone, _ = _stdf_of_a_run(pytester, tmp_path / str(index), node)
        assert [p.number for p in alone] == [expected[index]], chosen


# ── Part count record ────────────────────────────────────────────────


@pytest.mark.parametrize(("outcome", "good"), [("passed", 1), ("failed", 0), ("done", 0)])
def test_one_part_count_record_for_all_sites_before_mrr(outcome: str, good: int, tmp_path: Path):
    run = _Run()
    run.reading("rail", "v")
    run.write(tmp_path, outcome)
    [path] = tmp_path.rglob("*.stdf")
    records = _read_records(path)
    assert [r.id for r in records][-3:] == ["PRR", "PCR", "MRR"]
    [pcr] = [r for r in records if r.id == "PCR"]
    missing = 2**32 - 1
    counts = "HEAD_NUM PART_CNT RTST_CNT ABRT_CNT GOOD_CNT FUNC_CNT".split()
    assert [pcr.get_value(n) for n in counts] == [255, 1, missing, missing, good, missing]


# ── Equal numbers, and values that are saved as other values ─────────


EQUAL_PROJECT = """
import pytest


@pytest.mark.parametrize("v", [1, 1.0, 0, 0.0, -0.0, [1], [1.0]])
def test_equal(v, verify):
    verify("v_rail", 3.3, limit={"low": 3.0, "high": 3.6})
"""


def test_equal_numbers_share_a_number_and_warn(pytester: pytest.Pytester, tmp_path: Path):
    pytester.makeini(INI)
    pytester.makepyfile(test_equal=EQUAL_PROJECT)
    live, saved, warned = _stdf_of_a_run(pytester, tmp_path)
    assert live == saved
    expected = [_number("test_equal", v) for v in (1, 1, 0, 0, 0, [1], [1])]
    assert [p.number for p in saved] == expected
    # 1.0; 0.0 and -0.0; [1.0]
    assert [w.startswith("STDF test number") for w in warned] == [True] * 4


STR_ENUM_PROJECT = """
from enum import Enum

import pytest


class SE(str, Enum):
    A = "a"


@pytest.mark.parametrize("v", [SE.A])
def test_step(v, verify):
    verify("v_rail", 3.3, limit={"low": 3.0, "high": 3.6})


@pytest.mark.parametrize("v", [SE.A])
def test_loop(vectors, verify):
    for _ in vectors:
        verify("v_rail", 3.3, limit={"low": 3.0, "high": 3.6})
"""


def test_a_str_enum_is_written_as_it_is_saved(pytester: pytest.Pytester, tmp_path: Path):
    pytester.makeini(INI)
    pytester.makepyfile(test_str_enum=STR_ENUM_PROJECT)
    live, saved, _ = _stdf_of_a_run(pytester, tmp_path)
    assert live == saved
    assert [p.text for p in saved] == ["test_step/v_rail v=a", "test_loop/v_rail v=a"]
