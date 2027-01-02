"""Report generation core: data loading, formatting, and output.

Generate test reports in HTML, PDF, CSV, JSON formats from parquet test run
data. Provides both CLI and library interfaces.

Note: pyarrow.parquet and weasyprint are optional dependencies,
imported inline where needed to avoid hard requirements.
"""

import csv
import io
import json
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from testerkit.analysis.runs_query import RunsQuery
from testerkit.analysis.steps_query import StepsQuery
from testerkit.api.schemas import RunWarning, load_run_view
from testerkit.data._json_numbers import nested_text, spell_non_finite
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.index_wait import IndexNotReadyError
from testerkit.data.measurement_text import (
    bound_value,
    conditions_text,
    limit_text,
    mock_note,
    mock_roles,
    not_started_vectors,
    observed_lines,
    shown_reason,
    step_status,
)
from testerkit.data.models import Outcome, station_label
from testerkit.data.outcome_colors import outcome_css
from testerkit.data.step_names import with_files


@dataclass
class ReportData:
    """Format-independent report data extracted from a Parquet run."""

    # Run identity
    run_id: str = ""
    started_at: str = ""
    ended_at: str = ""
    outcome: str = ""

    # UUT
    uut_serial_number: str = ""
    uut_part_number: str = ""
    uut_revision: str = ""
    uut_lot_number: str = ""

    # Part
    part_definition: str = ""
    part_name: str = ""
    part_revision: str = ""

    # Station: what lists call it (Y359), and the parts a report shows on their own
    station: str = ""
    station_definition: str = ""
    station_hostname: str = ""
    station_location: str = ""

    # Fixture
    fixture_definition: str = ""

    # Execution context
    operator_id: str = ""
    project_name: str = ""
    test_phase: str = ""
    run_rehearsal: bool = False
    git_commit: str = ""
    git_branch: str = ""
    git_remote: str = ""

    # Flat dicts with step context added (step_name, step_index, step_path).
    # Stored as dicts (not MeasurementView/InstrumentView) because Jinja2 templates
    # are a write boundary — model_dump(mode="json") is the correct conversion point.
    measurements: list[dict[str, Any]] = field(default_factory=list)
    instruments: list[dict[str, Any]] = field(default_factory=list)
    # Every step with its outcome, why it ended that way and what it observed; after a step,
    # its vectors that did not start.
    step_notes: list[dict[str, str]] = field(default_factory=list)
    # TesterKit's warnings during the run, each with the step it belongs to.
    warnings: list[RunWarning] = field(default_factory=list)

    # Summary stats
    total_measurements: int = 0
    passed_measurements: int = 0
    failed_measurements: int = 0
    skipped_measurements: int = 0
    error_measurements: int = 0
    step_names: list[str] = field(default_factory=list)
    pass_rate: float = 0.0

    @property
    def mock_roles(self) -> list[str]:
        """The mock instruments the run used."""
        return mock_roles(self.instruments)[0]

    def mock_note(self, measurement: Mapping[str, Any]) -> str:
        """What to say at a measurement of a mock in a run that also has real instruments."""
        return mock_note(measurement.get("instrument_role"), mock_roles(self.instruments)[1])


def load_run_data(run_id: str, data_dir: str | None = None) -> ReportData:
    """Load a test run into ReportData via the typed run-detail composition.

    Structure (run / steps / measurements) comes from
    :func:`load_run_view`. Extra report-only fields not in
    ``RunView`` (``uut_revision``, ``part_name``,
    ``git_commit``, etc.) are sniffed from the first measurement
    row when available and default to "" otherwise — typical for
    measurement-less runs.

    Args:
        run_id: Full or partial run ID.
        data_dir: Data directory. Defaults to the project's resolved data
            dir (``testerkit.yaml`` ``data_dir``, else the global default).

    Raises:
        FileNotFoundError: If no run with ``run_id`` exists.
    """
    if data_dir is None:
        data_dir = str(resolve_data_dir())
    run_view = load_run_view(run_id, data_dir=data_dir)
    if run_view is None:
        raise FileNotFoundError(f"No run found for '{run_id}' in {data_dir}/")

    # Flatten steps → per-measurement dicts, adding step context for template compat.
    measurements: list[dict[str, Any]] = []
    # A step is named with its file where tests of two files share its name.
    step_labels = with_files([(s.step_name, s.step_target) for s in run_view.steps])
    for step, step_label in zip(run_view.steps, step_labels, strict=True):
        for meas in step.measurements:
            flat = meas.model_dump(mode="json")
            # The report works with numbers. A JSON dump spells a NaN or infinite one as a word,
            # and the printed and HTML / CSV reports format numbers.
            flat.update(
                meas.model_dump(
                    include={"measurement_value", "limit_low", "limit_high", "limit_nominal"}
                )
            )
            for side, values in (("inputs", meas.inputs), ("outputs", meas.outputs)):
                for name, value in values.items():
                    if isinstance(value, float) and not math.isfinite(value):
                        flat[side][name] = value
            # The report files keep their short names; the API uses the stored ones (Y208).
            for name in ("value", "unit", "outcome"):
                flat[name] = flat.pop(f"measurement_{name}")
            flat["step_name"] = step_label
            flat["step_path"] = step.step_path
            flat["step_target"] = step.step_target
            flat["step_index"] = step.step_index
            flat["step_section"] = step.step_section
            flat["vector_index"] = meas._vector_index
            flat["step_retry"] = meas._step_retry
            flat["vector_retry"] = meas.vector_retry or 0
            measurements.append(flat)

    instruments = _load_instruments(run_view.run_id, data_dir)
    step_notes = _load_step_notes(
        run_view.run_id, data_dir, run_ended=run_view.ended_at is not None
    )

    # Extras not on RunView — sniff from the first measurement parquet
    # row when available. Empty defaults are fine for measurement-less runs.
    extras = _load_extras_from_parquet(run_view.run_id or run_id, data_dir)

    outcomes = [m.get("outcome") or "" for m in measurements]
    passed = sum(1 for o in outcomes if o == "passed")
    failed = sum(1 for o in outcomes if o == "failed")
    skipped = sum(1 for o in outcomes if o == "skipped")
    errored = sum(1 for o in outcomes if o == "errored")
    total = len(measurements)
    step_names = sorted(
        label for s, label in zip(run_view.steps, step_labels, strict=True) if s.step_name
    )

    station, hostname = _station(run_view.run_id, data_dir)
    return ReportData(
        run_id=run_view.run_id,
        started_at=_fmt_dt_raw(run_view.started_at),
        ended_at=_fmt_dt_raw(run_view.ended_at),
        outcome=run_view.outcome or "",
        uut_serial_number=run_view.uut_serial_number or "",
        uut_part_number=run_view.uut_part_number or "",
        uut_revision=extras.get("uut_revision", ""),
        uut_lot_number=extras.get("uut_lot_number", ""),
        part_definition=run_view.part_definition or "",
        part_name=extras.get("part_name", ""),
        part_revision=extras.get("part_revision", ""),
        station=station,
        station_definition=run_view.station_definition or "",
        station_hostname=hostname,
        station_location=extras.get("station_location", ""),
        fixture_definition=extras.get("fixture_definition", ""),
        operator_id=extras.get("operator_id", ""),
        project_name=extras.get("project_name", ""),
        test_phase=run_view.test_phase or "",
        run_rehearsal=bool(run_view.run_rehearsal),
        git_commit=extras.get("git_commit", ""),
        git_branch=extras.get("git_branch", ""),
        git_remote=extras.get("git_remote", ""),
        measurements=measurements,
        instruments=instruments,
        step_notes=step_notes,
        warnings=run_view.warnings,
        total_measurements=total,
        passed_measurements=passed,
        failed_measurements=failed,
        skipped_measurements=skipped,
        error_measurements=errored,
        step_names=step_names,
        pass_rate=round(passed / total * 100, 1) if total > 0 else 0.0,
    )


def _station(run_id: str, data_dir: str) -> tuple[str, str]:
    """The station of the run as every list names it, and the hostname."""
    with RunsQuery(_data_dir=Path(data_dir)) as query:
        run = query.get(run_id)
    if run is None:
        return "", ""
    label = station_label(
        name=run.station_name,
        definition=run.station_definition,
        serial_number=run.station_serial_number,
    )
    return label, run.station_hostname or ""


def _load_instruments(run_id: str, data_dir: str) -> list[dict[str, Any]]:
    """The instruments the run used, as the run recorded them (also with no readings)."""
    from testerkit.analysis.runs_query import RunsQuery

    with RunsQuery(_data_dir=Path(data_dir)) as query:
        return [view.model_dump(mode="json") for view in query.instruments(run_id)]


def _load_step_notes(run_id: str, data_dir: str, *, run_ended: bool) -> list[dict[str, str]]:
    """Every step in the order run, each followed by its vectors that did not start."""
    with StepsQuery(_data_dir=Path(data_dir)) as query:
        steps = query.list_for_run(run_id, include_incomplete=True)
        vectors = query.list_vectors_for_run(run_id, include_incomplete=True)
    notes = []
    # Setup and cleanup are named only when the run has them, as ``testerkit show`` does.
    with_sections = any(s.step_section in ("setup", "cleanup") for s in steps)
    ordered = sorted(steps, key=lambda s: s.step_index or 0)
    names = with_files([(s.step_name or s.step_path or "", s.step_target) for s in ordered])
    for step, name in zip(ordered, names, strict=True):
        if with_sections and step.step_section:
            name += f" [{step.step_section}]"
        if step.step_retry:
            name += f", retry {step.step_retry}"
        status = step_status(step, run_ended=run_ended)
        notes.append(
            {
                "step_name": name,
                "outcome": status,
                "message": shown_reason(step.message or "", status),
                "observed": "\n".join(observed_lines(step, steps, vectors)),
            }
        )
        for vector in not_started_vectors(step, steps, vectors):
            at = conditions_text(vector.inputs)
            word = vector.outcome or "not_started"
            reason = shown_reason(vector.message or "", word)
            notes.append(
                {
                    "step_name": name,
                    "outcome": word,
                    "message": f"{f'at {at}: ' if at else ''}{reason}",
                    "observed": "",
                }
            )
    return notes


def _load_extras_from_parquet(run_id: str, data_dir: str) -> dict[str, str]:
    """Sniff report-only fields from the first measurement row.

    The runs table doesn't denormalize every column the unified row schema carries
    (``uut_revision``, ``part_name``, ``git_commit``, …). Query the
    daemon's ``measurements`` view (parquet glob with ``union_by_name``)
    for one row matching this run; predicate pushdown on ``run_id``
    finds it without reading other files. Returns empty dict for
    measurement-less runs.
    """
    from testerkit.data.run_store import RunStore

    store = RunStore(_data_dir=Path(data_dir))
    try:
        rows = store.get_measurements(run_id)
    except IndexNotReadyError:
        raise
    except Exception:  # noqa: BLE001 — extras are optional; daemon unavailable is fine
        return {}
    finally:
        store.close()
    if not rows:
        return {}
    first = rows[0]
    return {
        k: str(first.get(k) or "")
        for k in (
            "uut_revision",
            "uut_lot_number",
            "part_name",
            "part_revision",
            "station_location",
            "fixture_definition",
            "operator_id",
            "project_name",
            "git_commit",
            "git_branch",
            "git_remote",
        )
    }


def _fmt_dt_raw(val: Any) -> str:
    """Format a datetime value from Parquet to ISO string.

    Kept as the canonical UTC ISO form on :class:`ReportData` so other
    consumers (e.g. the terminal ``testerkit show`` summary) can re-render it.
    The report *writers* localize via :func:`_to_report_ts` at write time.
    """
    if val is None:
        return ""
    if isinstance(val, datetime):
        return val.isoformat()
    return str(val)


# -- Report timezone rendering ------------------------------------------------
#
# A report is a single self-contained document rendered in ONE timezone, stated
# once (banner / metadata / header). Default is the local timezone; ``--utc``
# switches the whole report to UTC. Every timestamp is plain
# ``YYYY-MM-DD HH:MM:SS`` (no per-value offset) because the zone is declared
# once for the document — the standard "all times are in <zone>" convention.
# Stored values are UTC instants; conversion happens only here, at the edge.


def _report_zone_label(*, utc: bool) -> str:
    """Human label for the report's timezone, e.g. ``"MDT (UTC-06:00)"`` or ``"UTC"``."""
    if utc:
        return "UTC"
    now_local = datetime.now().astimezone()
    offset = now_local.utcoffset() or timedelta(0)
    total_min = int(offset.total_seconds() // 60)
    sign = "+" if total_min >= 0 else "-"
    hours, minutes = divmod(abs(total_min), 60)
    name = now_local.tzname() or "local time"
    return f"{name} (UTC{sign}{hours:02d}:{minutes:02d})"


def _to_report_ts(val: Any, *, utc: bool) -> str:
    """Render a stored UTC timestamp in the report's zone as ``YYYY-MM-DD HH:MM:SS``.

    Accepts a ``datetime`` or an ISO string (the form stored on
    :class:`ReportData`). Naive values are treated as UTC (the storage
    convention). Returns ``""`` for empty input.
    """
    if not val:
        return ""
    if isinstance(val, datetime):
        dt = val
    else:
        try:
            dt = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
        except (ValueError, TypeError):
            return str(val)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    dt = dt.astimezone(UTC) if utc else dt.astimezone()
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def generate_report(
    data: ReportData,
    output: Path | str,
    fmt: str = "html",
    template: str = "default",
    template_dir: str | None = None,
    *,
    utc: bool = False,
) -> Path:
    """Generate a report file from ReportData.

    Args:
        data: Report data to render.
        output: Output file path or directory.
        fmt: Format — html, pdf, json, csv.
        template: Template name (without .html extension).
        template_dir: Optional project template directory override.
        utc: Render the whole report in UTC. Default (``False``) renders in
            the local timezone. Either way the report states its timezone
            once (banner / metadata) and every timestamp is plain
            ``YYYY-MM-DD HH:MM:SS``.

    Returns:
        Path to the generated file.
    """
    output = Path(output)

    # If output is a directory, ends with /, or has no file extension
    # (e.g. "reports" without .html), auto-generate a filename inside it.
    if output.is_dir() or str(output).endswith("/") or not output.suffix:
        output.mkdir(parents=True, exist_ok=True)
        safe_id = data.run_id[:8] if data.run_id else "report"
        ext = "pdf" if fmt == "pdf" else fmt
        output = output / f"report_{safe_id}.{ext}"
    else:
        output.parent.mkdir(parents=True, exist_ok=True)

    if fmt == "json":
        _write_json(data, output, utc=utc)
    elif fmt == "csv":
        _write_csv(data, output)
    elif fmt == "html":
        _write_html(data, output, template, template_dir, utc=utc)
    elif fmt == "pdf":
        _write_pdf(data, output, template, template_dir, utc=utc)
    else:
        raise ValueError(f"Unknown format: {fmt}")

    return output


def _write_json(data: ReportData, output: Path, *, utc: bool = False) -> None:
    """Write JSON report."""
    output.write_text(report_json(data, utc=utc))


def report_json(data: ReportData, *, utc: bool = False) -> str:
    """The text of the JSON report. Timestamps render in the report's timezone (stated once
    via the top-level ``timezone`` field) as ``YYYY-MM-DD HH:MM:SS``."""
    # vector_index, step_retry and vector_retry are the CSV report's columns.
    kept = [
        {k: v for k, v in m.items() if k not in ("vector_index", "step_retry", "vector_retry")}
        for m in data.measurements
    ]
    # Localize each measurement's timestamp to the report's zone (the only
    # datetime carried in measurement records); copy so ReportData is untouched.
    measurements = [
        (
            {**m, "measured_at": _to_report_ts(m["measured_at"], utc=utc)}
            if m.get("measured_at")
            else m
        )
        for m in kept
    ]
    obj = {
        "run_id": data.run_id,
        "timezone": _report_zone_label(utc=utc),
        "started_at": _to_report_ts(data.started_at, utc=utc),
        "ended_at": _to_report_ts(data.ended_at, utc=utc),
        "outcome": data.outcome,
        "uut": {
            "serial_number": data.uut_serial_number,
            "part_number": data.uut_part_number,
            "revision": data.uut_revision,
            "lot_number": data.uut_lot_number,
        },
        "part": {
            "definition": data.part_definition,
            "name": data.part_name,
            "revision": data.part_revision,
        },
        "station": {
            "definition": data.station_definition,
            "hostname": data.station_hostname,
            "location": data.station_location,
        },
        "fixture_definition": data.fixture_definition,
        "operator_id": data.operator_id,
        "project_name": data.project_name,
        "test_phase": data.test_phase,
        "run_rehearsal": data.run_rehearsal,
        "git_commit": data.git_commit,
        "git_branch": data.git_branch,
        "git_remote": data.git_remote,
        "summary": {
            "total": data.total_measurements,
            "passed": data.passed_measurements,
            "failed": data.failed_measurements,
            "skipped": data.skipped_measurements,
            "error": data.error_measurements,
            "pass_rate": data.pass_rate,
        },
        # Measurements are JSON-safe (model_dump(mode="json")); measured_at
        # localized above to the report's zone.
        "measurements": measurements,
        "instruments": data.instruments,
        "warnings": [w.model_dump(mode="json") for w in data.warnings],
    }
    # NaN and infinity are not JSON: written as their words, as HTTP and MCP send them.
    return json.dumps(spell_non_finite(obj), indent=2, default=str) + "\n"


def _write_csv(data: ReportData, output: Path) -> None:
    """Write CSV report — one row per measurement."""
    if not data.measurements:
        output.write_text("")
        return

    columns = [
        "step_name",
        "step_section",
        "vector_index",
        "step_retry",
        "vector_retry",
        "measurement_name",
        "value",
        "unit",
        "limit_low",
        "limit_high",
        "limit_nominal",
        "limit_comparator",
        "outcome",
        "characteristic",
        "uut_pin",
        "instrument_role",
    ]
    inputs = list(dict.fromkeys(k for m in data.measurements for k in m.get("inputs") or {}))
    columns += [f"input_{name}" for name in inputs]

    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    for row in data.measurements:
        bounds = {k: bound_value(row.get(k)) for k in ("limit_low", "limit_high", "limit_nominal")}
        values = {
            f"input_{k}": nested_text(v) if isinstance(v, list | dict) else v
            for k, v in (row.get("inputs") or {}).items()
        }
        writer.writerow({**row, **bounds, **values})

    output.write_text(buf.getvalue())


def _resolve_template(template: str, template_dir: str | None) -> str:
    """Resolve and read a Jinja2 template.

    Resolution order:
    1. Project templates: {template_dir}/{template}.html or reports/templates/{template}.html
    2. Built-in templates: testerkit/reports/templates/{template}.html
    """
    # Project templates
    project_paths = []
    if template_dir:
        project_paths.append(Path(template_dir) / f"{template}.html")
    project_paths.append(Path("reports") / "templates" / f"{template}.html")

    for p in project_paths:
        if p.exists():
            return p.read_text()

    # Built-in templates
    builtin = Path(__file__).parent / "templates" / f"{template}.html"
    if builtin.exists():
        return builtin.read_text()

    raise FileNotFoundError(
        f"Template '{template}' not found. Searched: "
        f"{', '.join(str(p) for p in project_paths)}, {builtin}"
    )


def _render_html(
    data: ReportData, template: str, template_dir: str | None, *, utc: bool = False
) -> str:
    """Render HTML from template and data.

    Timestamps render in the report's timezone via the ``fmt_dt`` filter; the
    zone is exposed to the template once as ``report_tz`` for the banner.
    """
    from jinja2 import Environment

    template_str = _resolve_template(template, template_dir)
    env = Environment(autoescape=True)
    env.filters["fmt_dt"] = lambda v: _to_report_ts(v, utc=utc)
    env.filters["fmt_value"] = _filter_fmt_value
    env.filters["fmt_conditions"] = _conditions_filter(data.measurements)
    env.filters["fmt_limit"] = _filter_fmt_limit
    env.filters["outcome_css"] = lambda v: outcome_css(v or "")

    tmpl = env.from_string(template_str)
    return tmpl.render(data=data, report_tz=_report_zone_label(utc=utc))


def _write_html(
    data: ReportData, output: Path, template: str, template_dir: str | None, *, utc: bool = False
) -> None:
    """Write HTML report."""
    html = _render_html(data, template, template_dir, utc=utc)
    output.write_text(html)


def _write_pdf(
    data: ReportData, output: Path, template: str, template_dir: str | None, *, utc: bool = False
) -> None:
    """Write PDF report via WeasyPrint."""
    try:
        from weasyprint import HTML
    except ImportError:
        raise ImportError(
            "PDF reports require weasyprint. Install with: pip install 'testerkit[pdf]'"
        )

    html = _render_html(data, template, template_dir, utc=utc)
    HTML(string=html).write_pdf(str(output))


# -- Jinja2 filters --


def _conditions_filter(measurements: list[dict[str, Any]]) -> Callable[[dict[str, Any]], str]:
    """What tells one reading of a step from another: the vector's inputs and the attempt."""
    vectors: dict[tuple[str, str | None], set[int]] = {}
    for m in measurements:
        if m.get("vector_index") is not None:
            step = (m["step_path"], m.get("step_target"))
            vectors.setdefault(step, set()).add(m["vector_index"])

    def text(m: dict[str, Any]) -> str:
        at = conditions_text(m.get("inputs") or {})
        # A vector without inputs is named by its number, as on the run page.
        if not at and len(vectors.get((m["step_path"], m.get("step_target")), ())) > 1:
            at = f"vector {m['vector_index']}"
        # A test that is not swept has no vector: its attempts are the step's.
        if retry := m.get("vector_retry") or m.get("step_retry"):
            at = f"{at}, retry {retry}" if at else f"retry {retry}"
        return at

    return text


def _filter_fmt_limit(m: dict[str, Any]) -> str:
    """The limit of a reading, in the words of ``testerkit show``."""
    limit = limit_text(
        m.get("limit_low"),
        m.get("limit_high"),
        m.get("limit_nominal"),
        m.get("limit_comparator"),
    )
    # ``measure`` keeps a limit for reference and judges nothing.
    if limit and m.get("outcome") == Outcome.DONE:
        limit += " (not judged)"
    return limit


def _filter_fmt_value(val: Any) -> str:
    """Format a measurement value for display in HTML reports.

    Distinct from datasheet.py's _fmt_value: operates on scalar floats only,
    no SI prefix — just decimal precision scaling by magnitude.
    """
    if val is None:
        return "—"
    if isinstance(val, float):
        if abs(val) >= 1000:
            return f"{val:.1f}"
        if abs(val) >= 1:
            return f"{val:.3f}"
        if abs(val) >= 0.001:
            return f"{val:.6f}"
        return f"{val:.9f}"
    return str(val)
