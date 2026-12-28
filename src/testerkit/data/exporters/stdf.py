"""STDF subscriber — Semi-ATE-STDF library.

EventSubscriber that accumulates events and writes STDF V4 binary on close.
Record sequence: FAR → MIR → PIR → PTR* → PRR → MRR.

STDF V4 is inherently flat: one PIR/PRR pair per part insertion, PTR
records for each parametric result. There is no step hierarchy concept
in the spec — the step path is encoded in TEST_TXT as ``path/measurement``,
followed by the values of the step's sweeps, and of its fixtures' ``params`` and
``pytest_generate_tests``.
InstrumentConnected events are not captured because STDF has no
equipment identity records beyond the MIR NODE_NAM field.
"""

from __future__ import annotations

import calendar
import math
import warnings
from collections.abc import Callable
from pathlib import Path
from typing import Any

from Semi_ATE.STDF import FAR, MIR, MRR, PIR, PRR, PTR  # pyright: ignore[reportMissingImports]
from Semi_ATE.STDF.STDR import STDFError  # pyright: ignore[reportMissingImports]

from testerkit.data._atomic import atomic_output
from testerkit.data._json_safe import value_key
from testerkit.data.event_log import EventSubscriber
from testerkit.data.events import (
    MeasurementRecorded,
    RunEnded,
    RunStarted,
    StepsDiscovered,
    StepStarted,
    VectorEnded,
    VectorStarted,
)
from testerkit.data.exporters._stdf_test_number import stdf_test_number
from testerkit.data.run_counts import run_counts
from testerkit.data.subscribers._output_file import OutputFile
from testerkit.models.test_config import sweep_layer_rows


def _dt_to_epoch(dt: object) -> int:
    """Convert datetime to Unix epoch uint32. Returns 0 if None."""
    if dt is None:
        return 0
    return int(calendar.timegm(dt.timetuple()))  # type: ignore[union-attr]


# Flag bytes as STDF V4 numbers their bits: bit 0 is 0x01.
_TEST_NO_RESULT = 0x02  # TEST_FLG: the RESULT field is not valid
_TEST_NOT_EXECUTED = 0x10
_TEST_NO_VERDICT = 0x40  # completed with no pass/fail indication
_TEST_FAILED = 0x80
_PART_FAILED = 0x08  # PART_FLG
_PART_NO_VERDICT = 0x10
_PARM_ABOVE_HIGH = 0x08  # PARM_FLG
_PARM_BELOW_LOW = 0x10
_PARM_LOW_EQUAL_PASSES = 0x40
_PARM_HIGH_EQUAL_PASSES = 0x80
_OPT_ALWAYS = 0x02 | 0x04 | 0x08  # OPT_FLAG: reserved bit, no low and no high spec limit
_OPT_NO_LOW_LIMIT = 0x40
_OPT_NO_HIGH_LIMIT = 0x80


def _flags(byte: int) -> list[str]:
    """A flag byte as Semi-ATE takes it: eight digits, bit 7 first."""
    return list(f"{byte:08b}")


def _make_test_flg(outcome: str | None, value: float | None) -> int:
    """TEST_FLG of a reading."""
    valid = value is not None and math.isfinite(value)
    no_result = 0 if valid else _TEST_NO_RESULT
    # outcome=None at finalize means the row was collected but never
    # ran ("Planned" in legacy parlance / TestStand convention).
    if outcome is None or outcome == "skipped":
        return no_result | _TEST_NOT_EXECUTED | _TEST_NO_VERDICT
    if outcome == "passed":
        return no_result
    if outcome == "failed":
        return no_result | _TEST_FAILED
    if outcome == "done":
        return no_result | _TEST_NO_VERDICT
    # errored, aborted, terminated: what was read can't be used
    return _TEST_NO_RESULT | _TEST_NO_VERDICT


def _limit_flags(m: MeasurementRecorded) -> tuple[int, int]:
    """OPT_FLAG and PARM_FLG: which limits there are, whether a value equal to a limit
    passes, and whether the value is beyond one."""
    comp = m.limit_comparator or "GELE"
    low, high = m.limit_low, m.limit_high

    has_low = low is not None and comp not in ("EQ", "NE", "LT", "LE")
    has_high = high is not None and comp not in ("EQ", "NE", "GT", "GE")

    opt_flag = _OPT_ALWAYS
    if not has_low:
        opt_flag |= _OPT_NO_LOW_LIMIT
    if not has_high:
        opt_flag |= _OPT_NO_HIGH_LIMIT

    # A record that isn't tied to an execution has a PARM_FLG of zero.
    if _make_test_flg(m.outcome, m.value) & _TEST_NOT_EXECUTED:
        return opt_flag, 0

    value = m.value if m.value is not None and math.isfinite(m.value) else None
    parm_flg = 0
    if has_low and comp in ("GE", "GELE", "GELT"):
        parm_flg |= _PARM_LOW_EQUAL_PASSES
    if has_high and comp in ("LE", "GELE", "GTLE"):
        parm_flg |= _PARM_HIGH_EQUAL_PASSES
    # "Higher than" and "lower than": a value equal to a limit is neither, also when
    # that limit is exclusive.
    if value is not None:
        if high is not None and has_high and value > high:
            parm_flg |= _PARM_ABOVE_HIGH
        if low is not None and has_low and value < low:
            parm_flg |= _PARM_BELOW_LOW

    return opt_flag, parm_flg


def _pack_record(rec: object) -> bytes:
    """Pack a Semi-ATE STDF record to bytes.

    Semi-ATE's __repr__ returns bytes (the binary STDF record), not str.
    """
    return rec.__repr__()  # type: ignore[return-value]


def _build_ptr(
    test_num: int,
    site_num: int,
    test_txt: str,
    m: MeasurementRecorded,
) -> bytes:
    """Build and pack a single PTR record."""
    opt_flag, parm_flg = _limit_flags(m)
    ptr = PTR()
    ptr.set_value("TEST_NUM", test_num)
    ptr.set_value("HEAD_NUM", 1)
    ptr.set_value("SITE_NUM", site_num)
    ptr.set_value("TEST_FLG", _flags(_make_test_flg(m.outcome, m.value)))
    ptr.set_value("PARM_FLG", _flags(parm_flg))
    ptr.set_value("RESULT", m.value if m.value is not None and math.isfinite(m.value) else 0.0)
    ptr.set_value("TEST_TXT", test_txt)
    ptr.set_value("OPT_FLAG", _flags(opt_flag))
    if m.limit_low is not None:
        ptr.set_value("LO_LIMIT", m.limit_low)
    if m.limit_high is not None:
        ptr.set_value("HI_LIMIT", m.limit_high)
    if m.unit:
        ptr.set_value("UNITS", m.unit)
    return _pack_record(ptr)


# ── Event subscriber ────────────────────────────────────────────────


class StdfSubscriber(EventSubscriber):
    """EventSubscriber that writes STDF V4 binary on close."""

    format_name = "stdf"
    write_errors = (STDFError, OverflowError)
    event_types: set[type] = {
        RunStarted,
        StepsDiscovered,
        StepStarted,
        VectorStarted,
        VectorEnded,
        MeasurementRecorded,
        RunEnded,
    }

    def __init__(
        self,
        output_dir: Path,
        *,
        on_output: Callable[[OutputFile], None] | None = None,
    ) -> None:
        self._output_dir = output_dir / "exports" / "stdf"
        self._on_output = on_output
        self._run_started: RunStarted | None = None
        self._measurements: list[MeasurementRecorded] = []
        # A step is its path and its position: two tests of one name share the path.
        # The plan's sweep names of a step: those around it, and its own.
        self._sweep_names: dict[tuple[str, int], tuple[list[str], list[str]]] = {}
        # The plan's params of a step: by name, the keys of the simple values.
        self._params: dict[tuple[str, int], dict[str, set[str]]] = {}
        self._warned_params: set[tuple[str, int, str]] = set()
        # The rows of the sweeps around a step, one for each pass.
        self._outer_rows: dict[tuple[str, int], list[dict[str, Any]]] = {}
        # The values as they were set, before the test ran: by (step, pass) for the
        # values around a step, by (step, pass, vector, attempt) for a vector's.
        self._step_inputs: dict[tuple[str, int, int | None], dict[str, Any]] = {}
        self._vector_inputs: dict[tuple[str, int, int | None, int, int], dict[str, Any]] = {}
        # A test that takes ``vectors`` can have a vector around its whole loop. It stands
        # for the step itself, and is known by the vectors that start inside it.
        self._open_vectors: dict[tuple[str, int, int | None], list[tuple[Any, ...]]] = {}
        self._around_loop: set[tuple[Any, ...]] = set()
        # For a vector inside a loop, the values of the vector around it: those from before
        # the test ran, which the loop's own can have replaced.
        self._before_loop: dict[tuple[Any, ...], dict[str, Any]] = {}
        self._written = False

    def open(self) -> None:
        self._output_dir.mkdir(parents=True, exist_ok=True)

    def on_event(self, event: Any) -> None:
        if isinstance(event, RunStarted):
            self._run_started = event
        elif isinstance(event, StepsDiscovered):
            self._read_plan(event)
        elif isinstance(event, StepStarted):
            key = (event.step_path, event.step_index, event.vector_outer_index)
            self._step_inputs[key] = event.inputs
        elif isinstance(event, VectorStarted):
            vector = (
                event.step_path,
                event.step_index,
                event.vector_outer_index,
                event.vector_index,
                event.retry,
            )
            self._vector_inputs[vector] = event.inputs
            opened = self._open_vectors.setdefault(vector[:3], [])
            self._around_loop.update(opened)
            if opened:
                self._before_loop[vector] = self._vector_inputs[opened[0]]
            opened.append(vector)
        elif isinstance(event, VectorEnded):
            step = (event.step_path, event.step_index, event.vector_outer_index)
            if self._open_vectors.get(step):
                self._open_vectors[step].pop()
        elif isinstance(event, MeasurementRecorded):
            self._measurements.append(event)
        elif isinstance(event, RunEnded):
            self._write(event)

    def close(self) -> None:
        if not self._written:
            self._write()

    def _read_plan(self, plan: StepsDiscovered) -> None:
        for item in plan.items:
            around, within = (
                [layer for layer in layers if isinstance(layer, dict)]
                if isinstance(layers, list)
                else []
                for layers in (item.get("outer_sweeps"), item.get("sweeps"))
            )
            index = item.get("step_index")
            if not isinstance(index, int):
                continue
            step = str(item.get("step_path")), index
            outer, own = ([str(n) for layer in ls for n in layer] for ls in (around, within))
            self._sweep_names[step] = (outer, own)
            params = item.get("params")  # a run saved by an earlier version has none
            if isinstance(params, dict):
                self._params[step] = {
                    name: {value_key(value) for value in values}
                    for name, values in params.items()
                    if isinstance(values, list)
                }
            try:
                self._outer_rows[step] = sweep_layer_rows(around)
            except (ValueError, TypeError, KeyError, StopIteration):
                pass  # sweeps that don't expand: a missing value warns at its reading

    def _counted_values(self, m: MeasurementRecorded) -> dict[str, Any]:
        """The values that count in a reading's test number: those of the sweeps around
        its step, then its params, then those of its own sweeps.

        Only names that the plan sweeps or has as params count, with the values from before
        the test ran: those of the vector and the step, and for a sweep around the step that
        neither holds, those of the plan. A reading's own ``inputs`` are never read: they
        hold what the test configured, under a swept name too. A param's value counts when
        the plan holds it: any other value is left out with a warning.
        """
        step = (m.step_path, m.step_index)
        planned = step in self._sweep_names
        if planned:
            outer, own = self._sweep_names[step]
        else:  # the step of a test class has no entry: its sweeps are around its tests
            outer = [
                name
                for (path, _), (around, _) in self._sweep_names.items()
                if path.startswith(f"{m.step_path}/")
                for name in around
            ]
            own = []
        around_step = self._step_inputs.get((*step, m.vector_outer_index), {})
        values = around_step
        outside = m.vector_index is None  # a reading of the step itself
        before = values
        if m.vector_index is not None:
            key = (*step, m.vector_outer_index, m.vector_index, m.retry)
            outside = key in self._around_loop
            values = self._vector_inputs.get(key, around_step)
            before = self._before_loop.get(key, values)
        # A test can configure an outer name before its own loop: take the value from the step.
        values = values | {n: around_step[n] for n in outer if n in around_step and n not in own}
        # The plan's row for this pass, only when it agrees with what the step holds.
        rows = self._outer_rows.get(step, [])
        index = m.vector_outer_index
        row = rows[index] if index is not None and 0 <= index < len(rows) else {}
        if any(row[n] != around_step[n] for n in row.keys() & around_step.keys()):
            row = {}
        params = self._params.get(step, {})
        counted: dict[str, Any] = {}
        for name in [*outer, *params, *own]:
            if name in params:
                if name not in before:
                    self._warn_no_value(m, f"input {name}")
                elif value_key(before[name]) in params[name]:
                    counted[name] = before[name]
                elif (*step, name) not in self._warned_params:
                    self._warned_params.add((*step, name))
                    warnings.warn(
                        f"{m.step_path}/{m.measurement_name}: the value of {name} isn't a "
                        "number, text, true or false, so the STDF test number doesn't count "
                        f"it; readings that differ only in {name} share one number",
                        stacklevel=2,
                    )
            elif name in values:
                counted[name] = values[name]
            elif outside and name in own:
                continue  # its own sweep had set nothing yet, or no longer
            elif name in outer and name in row:
                counted[name] = row[name]
            elif planned:
                self._warn_no_value(m, f"swept input {name}")
        return counted

    def _warn_no_value(self, m: MeasurementRecorded, what: str) -> None:
        warnings.warn(
            f"{m.step_path}/{m.measurement_name}: the run holds no value of the {what}, "
            "so the STDF test number doesn't count it",
            stacklevel=3,
        )

    def _ptr_records(self, site_num: int) -> list[bytes]:
        records: list[bytes] = []
        named: dict[int, tuple[tuple[Any, ...], str]] = {}
        for m in self._measurements:
            values = self._counted_values(m)
            text = " ".join(
                [f"{m.step_path}/{m.measurement_name}", *(f"{k}={v}" for k, v in values.items())]
            )
            pin = m.uut_pin or None
            try:
                number = stdf_test_number(m.step_path, m.measurement_name, pin, values)
            except ValueError as exc:
                raise ValueError(f"no test number for {text}: {exc}; export as csv") from exc
            identity = (m.step_path, m.measurement_name, pin, values)
            label = text if pin is None else f"{text} at pin {pin}"
            first, first_label = named.setdefault(number, (identity, label))
            if first != identity:
                warnings.warn(
                    f"STDF test number {number} stands for two readings: {first_label} and {label}",
                    stacklevel=2,
                )
            try:
                records.append(_build_ptr(number, site_num, text, m))
            except OverflowError as exc:
                why = "a value or limit is too large for STDF's 32-bit numbers"
                raise OverflowError(f"{text}: {why}; export as csv") from exc
        return records

    def _write(self, ended: RunEnded | None = None) -> None:
        if self._written:
            return
        self._written = True

        s = self._run_started
        if not s:
            return

        # STDF SITE_NUM = site_index (0-based, emitted directly). site_index
        # is always present — a single-UUT run resolves to site 0.
        site_num = s.site_index

        records: list[bytes] = []

        # FAR
        far = FAR()
        far.set_value("CPU_TYPE", 2)
        far.set_value("STDF_VER", 4)
        records.append(_pack_record(far))

        # MIR
        mir = MIR()
        mir.set_value("SETUP_T", _dt_to_epoch(s.occurred_at))
        mir.set_value("START_T", _dt_to_epoch(s.occurred_at))
        mir.set_value("STAT_NUM", 1)
        # STDF's test mode: "P" for a run that counts, "D" for development and rehearsals.
        mir.set_value("MODE_COD", "P" if run_counts(s.test_phase, s.run_rehearsal) else "D")
        if s.uut_lot_number:
            mir.set_value("LOT_ID", s.uut_lot_number)
        if s.uut_part_number:
            mir.set_value("PART_TYP", s.uut_part_number)
        mir.set_value("NODE_NAM", s.station_definition or "")
        mir.set_value("JOB_NAM", s.project_name or "")
        if s.operator_id:
            mir.set_value("OPER_NAM", s.operator_id)
        if s.test_phase:
            mir.set_value("TEST_COD", s.test_phase)
        if s.git_commit:
            mir.set_value("JOB_REV", s.git_commit)
        records.append(_pack_record(mir))

        # PIR
        pir = PIR()
        pir.set_value("HEAD_NUM", 1)
        pir.set_value("SITE_NUM", site_num)
        records.append(_pack_record(pir))

        records.extend(self._ptr_records(site_num))

        # PRR
        outcome = ended.outcome if ended else None
        prr = PRR()
        prr.set_value("HEAD_NUM", 1)
        prr.set_value("SITE_NUM", site_num)
        if outcome == "passed":
            part_flg = 0
        else:
            part_flg = _PART_FAILED if outcome == "failed" else _PART_NO_VERDICT
        prr.set_value("PART_FLG", _flags(part_flg))
        prr.set_value("NUM_TEST", len(self._measurements))
        prr.set_value("HARD_BIN", 1 if outcome == "passed" else 0)
        prr.set_value("SOFT_BIN", 1 if outcome == "passed" else 0)
        prr.set_value("PART_ID", s.uut_serial_number)
        records.append(_pack_record(prr))

        # MRR
        mrr = MRR()
        # A ``derived`` end is one TesterKit wrote later for a run that never ended.
        finished = ended.occurred_at if ended and not ended.derived else None
        mrr.set_value("FINISH_T", _dt_to_epoch(finished))
        records.append(_pack_record(mrr))

        run_id = self._short_run_id(s.run_id)
        out_file = self._output_dir / f"{run_id}.stdf"
        with atomic_output(out_file) as partial:
            partial.write_bytes(b"".join(records))

        if self._on_output:
            self._on_output(OutputFile(path=out_file, format="stdf", run_id=run_id))
