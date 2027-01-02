"""STDF subscriber — Semi-ATE-STDF library.

EventSubscriber that accumulates events and writes STDF V4 binary on close.
Record sequence: FAR → MIR → PIR → PTR* → PRR → MRR.

STDF V4 is inherently flat: one PIR/PRR pair per part insertion, PTR
records for each parametric result. There is no step hierarchy concept
in the spec — the step path is encoded in TEST_TXT as ``path/measurement``,
followed by the values of the step's sweeps, and of its fixtures' ``params`` and
``pytest_generate_tests``. STDF text is ASCII: every text field goes through ``_record``.
InstrumentConnected events are not captured because STDF has no
equipment identity records beyond the MIR NODE_NAM field.
"""

from __future__ import annotations

import calendar
import json
import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic_core import to_jsonable_python
from Semi_ATE.STDF import FAR, MIR, MRR, PCR, PIR, PRR, PTR  # pyright: ignore[reportMissingImports]
from Semi_ATE.STDF.STDR import STDFError  # pyright: ignore[reportMissingImports]

from testerkit.config_errors import warn
from testerkit.data._atomic import atomic_output
from testerkit.data._json_safe import json_safe, value_key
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


# The usual ASCII spelling of the characters that units are written with (Y346). In other text
# they get their code, like every other character outside ASCII.
_UNIT_SPELLINGS = {
    "\N{MICRO SIGN}": "u",
    "\N{GREEK SMALL LETTER MU}": "u",
    "\N{OHM SIGN}": "ohm",
    "\N{GREEK CAPITAL LETTER OMEGA}": "ohm",
    "\N{DEGREE SIGN}": "deg",
    "\N{DEGREE CELSIUS}": "degC",
    "\N{DEGREE FAHRENHEIT}": "degF",
}
_UNKNOWN_COUNT = 2**32 - 1  # STDF's "missing" for a count in a PCR
_TEXT_LIMIT = 255  # the length of a C*n field is one byte
# The fields that identify the unit: the warning about changed texts always names these.
_NAMED_FIRST = ("PART_ID", "LOT_ID", "PART_TYP")


def _stdf_text(text: str, spellings: dict[str, str] | None = None) -> str:
    """*text* as an STDF file can hold it (Y346): ASCII, at most 255 characters.

    A character outside ASCII is written as its spelling in *spellings*, else as its code,
    ``<U+00B5>``. A ``<`` that starts ``<U+`` in *text* is written as its code too, so that
    two texts never become one. So are spaces, tabs and line ends at the start and end, which
    the Semi-ATE library would remove. A text that is too long is cut between characters,
    never inside a code.
    """
    first, last = len(text) - len(text.lstrip()), len(text.rstrip())
    parts = []
    for at, char in enumerate(text):
        if spellings and char in spellings:
            parts.append(spellings[char])
        elif not char.isascii() or not first <= at < last:
            parts.append(f"<U+{ord(char):04X}>")
        elif text.startswith("<U+", at):
            parts.append("<U+003C>")
        else:
            parts.append(char)
    written = ""
    for part in parts:
        if len(written) + len(part) > _TEXT_LIMIT:
            break
        written += part
    return written.rstrip()  # a cut can leave a space at the end


# Texts that were written differently, as (text, written), with the fields that held them.
_Changed = dict[tuple[str, str], set[str]]


def _changed_warning(changed: _Changed) -> str:
    """Names the serial, lot and part number, then at most ten other texts."""
    first = dict.fromkeys(
        pair for field in _NAMED_FIRST for pair, fields in changed.items() if field in fields
    )
    others = [pair for pair in changed if pair not in first]
    named = [*first, *others[:10]]
    shown = "; ".join(f"{old!r} is written as {new!r}" for old, new in named)
    more = f"; and {len(others) - 10} more" if len(others) > 10 else ""
    return f"STDF text is ASCII, at most {_TEXT_LIMIT} characters: {shown}{more}"


def _record(record: Any, changed: _Changed, /, **fields: Any) -> bytes:
    """Fill and pack a record, the only way one is made. Each text goes through
    :func:`_stdf_text`; *changed* collects those it wrote differently. A ``None`` field is
    left unset."""
    for name, value in fields.items():
        if value is None:
            continue
        if isinstance(value, str):
            if name == "UNITS":  # spaces around a unit mean nothing
                value = value.strip()
                text = _stdf_text(value, _UNIT_SPELLINGS)
            else:
                text = _stdf_text(value)
            if text != value:
                changed.setdefault((value, text), set()).add(name)
            value = text
        record.set_value(name, value)
    return _pack_record(record)


def _build_ptr(
    test_num: int,
    site_num: int,
    test_txt: str,
    m: MeasurementRecorded,
    changed: _Changed | None = None,
) -> bytes:
    """Build and pack a single PTR record."""
    opt_flag, parm_flg = _limit_flags(m)
    return _record(
        PTR(),
        {} if changed is None else changed,
        TEST_NUM=test_num,
        HEAD_NUM=1,
        SITE_NUM=site_num,
        TEST_FLG=_flags(_make_test_flg(m.outcome, m.value)),
        PARM_FLG=_flags(parm_flg),
        RESULT=m.value if m.value is not None and math.isfinite(m.value) else 0.0,
        TEST_TXT=test_txt,
        OPT_FLAG=_flags(opt_flag),
        LO_LIMIT=m.limit_low,
        HI_LIMIT=m.limit_high,
        UNITS=m.unit or None,
    )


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
        # The plan's stdf_values of a step: by name, the keys of the values that count.
        self._stdf_values: dict[tuple[str, int], dict[str, set[str]]] = {}
        self._warned_values: set[tuple[str, int, str]] = set()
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
                event.vector_retry,
            )
            self._vector_inputs[vector] = event.inputs
            opened = self._open_vectors.setdefault(vector[:3], [])
            self._around_loop.update(opened)
            if opened:
                self._before_loop[vector] = self._vector_inputs[opened[0]]
            opened.append(vector)
        elif isinstance(event, VectorEnded):
            step = (event.step_path, event.step_index, event.vector_outer_index)
            opened = self._open_vectors.get(step)  # a skipped vector never started
            if opened and opened[-1] == (*step, event.vector_index, event.vector_retry):
                opened.pop()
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
            listed = item.get("stdf_values")  # a run saved by an earlier version has none
            if isinstance(listed, dict):
                self._stdf_values[step] = {
                    name: {value_key(value) for value in values}
                    for name, values in listed.items()
                    if isinstance(values, list)
                }
            try:
                self._outer_rows[step] = sweep_layer_rows(around)
            except (ValueError, TypeError, KeyError, StopIteration):
                pass  # sweeps that don't expand: a missing value warns at its reading

    def _counted_values(self, m: MeasurementRecorded) -> dict[str, Any]:
        """The values that count in a reading's test number: those of the sweeps around
        its step, then its fixtures' params, then those of its own sweeps.

        Only names that the plan sweeps or has in ``stdf_values`` count, with the values from
        before the test ran: those of the vector and the step, and for a sweep around the step
        that neither holds, those of the plan. A reading's own ``inputs`` are never read: they
        hold what the test configured, under a swept name too. A value of a name in
        ``stdf_values`` counts when the plan lists it: any other is left out with a warning.
        """
        step = (m.step_path, m.step_index)
        planned = step in self._sweep_names
        if planned:
            outer, own = self._sweep_names[step]
            listed = self._stdf_values.get(step, {})
        else:  # the step of a test class has no entry: its sweeps are around its tests
            below = [s for s in self._sweep_names if s[0].startswith(f"{m.step_path}/")]
            outer = [name for s in below for name in self._sweep_names[s][0]]
            own = []
            listed = {
                name: keys
                for s in below
                for name, keys in self._stdf_values.get(s, {}).items()
                if name in outer
            }
        around_step = self._step_inputs.get((*step, m.vector_outer_index), {})
        values = around_step
        outside = m.vector_index is None  # a reading of the step itself
        before = values
        if m.vector_index is not None:
            key = (*step, m.vector_outer_index, m.vector_index, m.vector_retry)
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
        fixtures = [name for name in listed if name not in outer and name not in own]
        counted: dict[str, Any] = {}
        for name in [*outer, *fixtures, *own]:
            if name in fixtures:
                if name not in before:
                    self._warn_no_value(m, f"input {name}")
                    continue
                value = before[name]
            elif name in values:
                value = values[name]
            elif outside and name in own:
                continue  # its own sweep had set nothing yet, or no longer
            elif name in outer and name in row:
                value = row[name]
            else:
                if planned:
                    self._warn_no_value(m, f"swept input {name}")
                continue
            # A live event can hold the object itself: take it as a saved event holds it.
            if isinstance(value, (bytes, bytearray)):
                value = value.decode(errors="replace")
            value = to_jsonable_python(value, fallback=json_safe)
            if name not in listed or value_key(value) in listed[name]:
                counted[name] = value
            elif (*step, name) not in self._warned_values:
                self._warned_values.add((*step, name))
                if name in fixtures:
                    why = "isn't a number, text, true or false"
                else:
                    why = "is or holds something other than a number, text, true, false or None"
                warn(
                    f"{m.step_path}/{m.measurement_name}: the value of {name} {why}, "
                    "so the STDF test number doesn't count it; "
                    f"readings that differ only in {name} share one number",
                    stacklevel=2,
                )
        return counted

    def _warn_no_value(self, m: MeasurementRecorded, what: str) -> None:
        warn(
            f"{m.step_path}/{m.measurement_name}: the run holds no value of the {what}, "
            "so the STDF test number doesn't count it",
            stacklevel=3,
        )

    def _ptr_records(self, site_num: int, changed: _Changed) -> list[bytes]:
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
            # As text: 1 and 1.0 are equal in Python and have one number, and are two values.
            identity = (m.step_path, m.measurement_name, pin, json.dumps(values, sort_keys=True))
            label = text if pin is None else f"{text} at pin {pin}"
            first, first_label = named.setdefault(number, (identity, label))
            if first != identity:
                warn(
                    f"STDF test number {number} stands for two readings: {first_label} and {label}",
                    stacklevel=2,
                )
            try:
                records.append(_build_ptr(number, site_num, text, m, changed))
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
        changed: _Changed = {}

        records.append(_record(FAR(), changed, CPU_TYPE=2, STDF_VER=4))
        records.append(
            _record(
                MIR(),
                changed,
                SETUP_T=_dt_to_epoch(s.occurred_at),
                START_T=_dt_to_epoch(s.occurred_at),
                STAT_NUM=1,
                # STDF's test mode: "P" for a run that counts, "D" for development and
                # rehearsals.
                MODE_COD="P" if run_counts(s.test_phase, s.run_rehearsal) else "D",
                LOT_ID=s.uut_lot_number or None,
                PART_TYP=s.uut_part_number or None,
                NODE_NAM=s.station_definition or "",
                JOB_NAM=s.project_name or "",
                OPER_NAM=s.operator_id or None,
                TEST_COD=s.test_phase or None,
                JOB_REV=s.git_commit or None,
            )
        )
        records.append(_record(PIR(), changed, HEAD_NUM=1, SITE_NUM=site_num))

        records.extend(self._ptr_records(site_num, changed))

        outcome = ended.outcome if ended else None
        if outcome == "passed":
            part_flg = 0
        else:
            part_flg = _PART_FAILED if outcome == "failed" else _PART_NO_VERDICT
        records.append(
            _record(
                PRR(),
                changed,
                HEAD_NUM=1,
                SITE_NUM=site_num,
                PART_FLG=_flags(part_flg),
                NUM_TEST=len(self._measurements),
                HARD_BIN=1 if outcome == "passed" else 0,
                SOFT_BIN=1 if outcome == "passed" else 0,
                PART_ID=s.uut_serial_number,
            )
        )

        # A ``derived`` end is one TesterKit wrote later for a run that never ended.
        finished = ended.occurred_at if ended and not ended.derived else None
        records.append(
            _record(
                PCR(),
                changed,
                HEAD_NUM=255,  # all heads and sites
                SITE_NUM=0,
                PART_CNT=1,
                RTST_CNT=_UNKNOWN_COUNT,
                ABRT_CNT=_UNKNOWN_COUNT,
                GOOD_CNT=1 if outcome == "passed" else 0,
                FUNC_CNT=_UNKNOWN_COUNT,
            )
        )
        records.append(_record(MRR(), changed, FINISH_T=_dt_to_epoch(finished)))

        if changed:
            warn(_changed_warning(changed), stacklevel=2)

        run_id = self._short_run_id(s.run_id)
        out_file = self._output_dir / f"{run_id}.stdf"
        with atomic_output(out_file) as partial:
            partial.write_bytes(b"".join(records))

        if self._on_output:
            self._on_output(OutputFile(path=out_file, format="stdf", run_id=run_id))
