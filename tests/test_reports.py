"""Tests for report generation.

Storage: canonical singleton (project-local via repo's
``testerkit.yaml`` → ``<repo>/results/``). Per-test isolation is by
unique ``run_id`` (each ``sample_run`` mints a uuid4). Tests read
back through ``load_run_data(run_id)`` with no explicit
``data_dir`` so resolution falls through to the canonical
store the daemon already serves.
"""

import csv
import json
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from uuid import uuid4

import pytest

from testerkit.data.backends.parquet import ParquetBackend
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.models import UUT, Measurement, Outcome, TestRun, TestStep, TestVector
from testerkit.data.outcome_colors import outcome_css
from testerkit.data.run_store import RunStore
from testerkit.reports import core
from testerkit.reports.core import (
    ReportData,
    generate_report,
    load_run_data,
)


@pytest.fixture
def sample_run():
    """Create a test run with known data."""
    run = TestRun(
        run_id=uuid4(),
        started_at=datetime(2026, 2, 7, 12, 0, 0, tzinfo=UTC),
        ended_at=datetime(2026, 2, 7, 12, 5, 0, tzinfo=UTC),
        uut=UUT(uut_serial_number="SN-001", uut_part_number="PN-100", uut_revision="A"),
        station_definition="bench_01",
        station_name="Power bench",
        station_serial_number="BENCH-1",
        part_definition="widget_v1",
        part_name="Widget",
        operator_id="test_op",
        test_phase="development",
        git_commit="abc123",
        outcome=Outcome.PASSED,
        steps=[
            TestStep(
                name="test_voltage",
                outcome=Outcome.PASSED,
                vectors=[
                    TestVector(
                        outcome=Outcome.PASSED,
                        measurements=[
                            Measurement(
                                name="vout",
                                value=3.301,
                                unit="V",
                                limit_low=3.0,
                                limit_high=3.6,
                                outcome=Outcome.PASSED,
                            ),
                            Measurement(
                                name="vout_ripple",
                                value=0.015,
                                unit="V",
                                limit_high=0.050,
                                outcome=Outcome.PASSED,
                            ),
                        ],
                    )
                ],
            ),
            TestStep(
                name="test_current",
                outcome=Outcome.FAILED,
                vectors=[
                    TestVector(
                        outcome=Outcome.FAILED,
                        measurements=[
                            Measurement(
                                name="iout",
                                value=2.5,
                                unit="A",
                                limit_low=0.0,
                                limit_high=2.0,
                                outcome=Outcome.FAILED,
                            ),
                        ],
                    )
                ],
            ),
        ],
    )
    return run


@pytest.fixture
def data_dir(sample_run):
    """Save sample run to the canonical data_dir.

    Per-test isolation is via the ``sample_run.run_id`` (uuid4) which
    is the parquet filename's run_id segment. Saving only writes the
    file, so the canonical daemon is told about it here and
    ``load_run_data`` can find the run via the daemon's index.
    """
    rd = resolve_data_dir()
    backend = ParquetBackend(data_dir=rd)
    parquet_path = backend.save_test_run(sample_run)
    notifier = RunStore()
    try:
        notifier.notify_new_run(parquet_path)
    finally:
        notifier.close()
    return rd


@pytest.fixture
def run_id(sample_run):
    return str(sample_run.run_id)


class TestLoadRunData:
    def test_basic_fields(self, data_dir, run_id):
        data = load_run_data(run_id, str(data_dir))
        assert data.run_id == run_id
        assert data.uut_serial_number == "SN-001"
        assert data.station_definition == "bench_01"
        assert data.part_definition == "widget_v1"
        assert data.operator_id == "test_op"
        assert data.git_commit == "abc123"

    def test_measurement_stats(self, data_dir, run_id):
        data = load_run_data(run_id, str(data_dir))
        assert data.total_measurements == 3
        assert data.passed_measurements == 2
        assert data.failed_measurements == 1
        assert data.pass_rate == 66.7

    def test_step_names(self, data_dir, run_id):
        data = load_run_data(run_id, str(data_dir))
        assert "test_voltage" in data.step_names
        assert "test_current" in data.step_names

    def test_not_found(self, data_dir):
        with pytest.raises(FileNotFoundError):
            load_run_data("nonexistent", str(data_dir))


class TestGenerateReport:
    def test_json(self, data_dir, run_id, tmp_path):
        data = load_run_data(run_id, str(data_dir))
        out = generate_report(data, tmp_path / "report.json", fmt="json")
        assert out.exists()
        obj = json.loads(out.read_text())
        assert obj["run_id"] == run_id
        assert obj["summary"]["total"] == 3
        assert obj["summary"]["passed"] == 2
        assert obj["uut"]["serial_number"] == "SN-001"
        assert len(obj["measurements"]) == 3

    def test_csv(self, data_dir, run_id, tmp_path):
        data = load_run_data(run_id, str(data_dir))
        out = generate_report(data, tmp_path / "report.csv", fmt="csv")
        assert out.exists()
        lines = out.read_text().strip().split("\n")
        assert len(lines) == 4  # header + 3 measurements
        assert "measurement_name" in lines[0]

    def test_csv_preserves_nominal_and_comparator(self, tmp_path):
        data = ReportData(
            measurements=[
                {
                    "measurement_name": "ne",
                    "value": 3.2,
                    "limit_nominal": 3.3,
                    "limit_comparator": "NE",
                },
                {
                    "measurement_name": "zero",
                    "value": 0,
                    "limit_nominal": 0,
                    "limit_comparator": "EQ",
                },
                {"measurement_name": "unlimited", "value": 1},
                {
                    "measurement_name": "scaled",
                    "value": 3.4,
                    "limit_nominal": 3.4484999999999997,
                    "limit_comparator": "EQ",
                },
            ]
        )
        out = generate_report(data, tmp_path / "report.csv", fmt="csv")
        with out.open(newline="") as stream:
            rows = list(csv.DictReader(stream))
        assert "nominal" not in rows[0]
        assert [(r["limit_nominal"], r["limit_comparator"]) for r in rows] == [
            ("3.3", "NE"),
            ("0.0", "EQ"),
            ("", ""),
            ("3.4485", "EQ"),
        ]

    def test_html(self, data_dir, run_id, tmp_path):
        data = load_run_data(run_id, str(data_dir))
        out = generate_report(data, tmp_path / "report.html", fmt="html")
        assert out.exists()
        html = out.read_text()
        assert "Test Report" in html
        assert "Power bench · BENCH-1" in html
        assert "SN-001" in html
        assert "vout" in html

    def test_directory_output(self, data_dir, run_id, tmp_path):
        data = load_run_data(run_id, str(data_dir))
        out_dir = tmp_path / "reports"
        out = generate_report(data, out_dir, fmt="json")
        assert out.parent == out_dir
        assert out.suffix == ".json"

    def test_nan_and_infinity_are_printed(self, sample_run, request, tmp_path):
        vector = sample_run.steps[0].vectors[0]
        vector.inputs = {"vin": float("inf")}
        vector.measurements[0].value = float("nan")
        data_dir = request.getfixturevalue("data_dir")
        data = load_run_data(str(sample_run.run_id), str(data_dir))

        rows = generate_report(data, tmp_path / "r.csv", fmt="csv").read_text().splitlines()
        assert ",vout,nan," in rows[1] and rows[1].endswith(",inf")
        text = generate_report(data, tmp_path / "r.json", fmt="json").read_text()
        first = json.loads(text, parse_constant=pytest.fail)["measurements"][0]
        assert (first["value"], first["inputs"]) == ("NaN", {"vin": "Infinity"})

    def test_pdf_requires_weasyprint(self, data_dir, run_id, tmp_path):
        """PDF generation requires weasyprint — test import error handling."""
        data = load_run_data(run_id, str(data_dir))
        try:
            import weasyprint  # noqa: F401

            out = generate_report(data, tmp_path / "report.pdf", fmt="pdf")
            assert out.exists()
        except ImportError:
            with pytest.raises(ImportError, match="weasyprint"):
                generate_report(data, tmp_path / "report.pdf", fmt="pdf")


class TestTemplateResolution:
    def test_project_template_overrides(self, data_dir, run_id, tmp_path):
        data = load_run_data(run_id, str(data_dir))

        # Create a project template
        tmpl_dir = tmp_path / "templates"
        tmpl_dir.mkdir()
        (tmpl_dir / "custom.html").write_text("<h1>Custom: {{ data.run_id }}</h1>")

        out = generate_report(
            data,
            tmp_path / "report.html",
            fmt="html",
            template="custom",
            template_dir=str(tmpl_dir),
        )
        html = out.read_text()
        assert "Custom:" in html
        assert run_id in html

    def test_missing_template_raises(self, data_dir, run_id, tmp_path):
        data = load_run_data(run_id, str(data_dir))
        with pytest.raises(FileNotFoundError, match="nonexistent"):
            generate_report(data, tmp_path / "report.html", fmt="html", template="nonexistent")


class TestProjectConfig:
    def test_load_missing(self, tmp_path):
        from testerkit.store import load_project_config

        config = load_project_config(tmp_path)
        assert config.data_dir is None

    def test_load_valid(self, tmp_path):
        from testerkit.store import load_project_config

        (tmp_path / "testerkit.yaml").write_text("name: test\ndata_dir: my_results\n")
        config = load_project_config(tmp_path)
        assert config.data_dir == "my_results"


class TestCLI:
    def test_show_with_format(self, data_dir, run_id, tmp_path):
        from click.testing import CliRunner

        from testerkit.cli import main

        runner = CliRunner()
        out_file = str(tmp_path / "report.json")
        result = runner.invoke(
            main,
            [
                "show",
                run_id,
                "--data-dir",
                str(data_dir),
                "-f",
                "json",
                "-o",
                out_file,
            ],
        )
        assert result.exit_code == 0
        assert "Report generated" in result.output
        assert Path(out_file).exists()

    def test_show_json_prints_what_the_json_file_holds(self, data_dir, run_id, tmp_path):
        from click.testing import CliRunner

        from testerkit.cli import main

        runner = CliRunner()
        show = ["show", run_id, "--data-dir", str(data_dir)]
        out_file = tmp_path / "report.json"
        written = runner.invoke(main, [*show, "-f", "json", "-o", str(out_file)])
        assert written.exit_code == 0, written.output

        with runner.isolated_filesystem(temp_dir=tmp_path) as folder:
            printed = runner.invoke(main, [*show, "--json"])
            assert list(Path(folder).iterdir()) == []
        assert printed.exit_code == 0, printed.output
        assert printed.stdout == out_file.read_text()
        assert json.loads(printed.stdout)["run_id"] == run_id

    @pytest.mark.parametrize("extra", [["-f", "json"], ["-o", "out.json"]])
    def test_show_json_takes_no_report_option(self, extra):
        from click.testing import CliRunner

        from testerkit.cli import main

        result = CliRunner().invoke(main, ["show", "abc", "--json", *extra])
        assert result.exit_code == 2
        assert f"{extra[0]} does not apply" in result.stderr
        assert result.stdout == ""

    def test_show_terminal(self, data_dir, run_id):
        from click.testing import CliRunner

        from testerkit.cli import main

        runner = CliRunner()
        result = runner.invoke(
            main,
            [
                "show",
                run_id,
                "--data-dir",
                str(data_dir),
            ],
        )
        assert result.exit_code == 0
        assert "SN-001" in result.output
        assert "Station: Power bench · BENCH-1" in result.output


class TestReportTimezone:
    """Report timestamp rule: one timezone per report, stated once, bare format.

    A report renders in a single zone (local by default, UTC with ``--utc``);
    every timestamp is plain ``YYYY-MM-DD HH:MM:SS`` and the zone is declared
    once. These guard the pure helpers; the end-to-end render is covered by the
    generate_report tests above.
    """

    def test_utc_label(self) -> None:
        from testerkit.reports.core import _report_zone_label

        assert _report_zone_label(utc=True) == "UTC"

    def test_local_label_has_offset(self) -> None:
        from testerkit.reports.core import _report_zone_label

        label = _report_zone_label(utc=False)
        assert "UTC" in label and ("+" in label or "-" in label)

    def test_utc_render_from_aware(self) -> None:
        from testerkit.reports.core import _to_report_ts

        dt = datetime(2026, 6, 15, 8, 30, 0, tzinfo=UTC)
        assert _to_report_ts(dt, utc=True) == "2026-06-15 08:30:00"

    def test_utc_render_from_iso_string(self) -> None:
        from testerkit.reports.core import _to_report_ts

        # ReportData stores ISO strings; +offset is normalized to UTC.
        assert _to_report_ts("2026-06-15T14:30:00+06:00", utc=True) == "2026-06-15 08:30:00"

    def test_naive_string_assumed_utc(self) -> None:
        from testerkit.reports.core import _to_report_ts

        assert _to_report_ts("2026-06-15T08:30:00", utc=True) == "2026-06-15 08:30:00"

    def test_empty_is_blank(self) -> None:
        from testerkit.reports.core import _to_report_ts

        assert _to_report_ts("", utc=True) == ""
        assert _to_report_ts(None, utc=True) == ""

    def test_no_per_value_offset_in_output(self) -> None:
        from testerkit.reports.core import _to_report_ts

        # Bare format only — the zone is declared once, not per value.
        out = _to_report_ts(datetime(2026, 6, 15, 8, 30, 0, tzinfo=UTC), utc=False)
        assert "+" not in out and "Z" not in out and "UTC" not in out


class TestShowOfARetriedSweptRun:
    """What ``show`` reads of a run: each reading once, in order, with its attempt."""

    @pytest.fixture(scope="class")
    @classmethod
    def shown(cls):
        run = TestRun(
            run_id=uuid4(),
            started_at=datetime.now(UTC),
            station_definition="bench",
            uut=UUT(uut_serial_number="SN-SHOW"),
            outcome=Outcome.FAILED,
        )
        for attempt, outcome in enumerate((Outcome.FAILED, Outcome.PASSED)):
            run.steps.append(
                TestStep(
                    name="test_rail",
                    step_path="test_rail",
                    step_target="t.py::test_rail",
                    step_type="test",
                    retry=attempt,
                    outcome=outcome,
                    message="DMM did not answer" if attempt == 0 else None,
                    started_at=run.started_at,
                    measurements=[
                        Measurement(
                            name=name,
                            value=1.0,
                            outcome=outcome,
                            limit_high=3.4484999999999997,
                        )
                        for name in ("z_first", "a_second")
                    ],
                )
            )
        ParquetBackend(data_dir=resolve_data_dir()).save_test_run(run)
        with RunStore() as store:
            store.notify_new_run(next(resolve_data_dir().glob(f"runs/*/*{str(run.run_id)[:8]}*")))
        return load_run_data(str(run.run_id))

    def test_each_reading_shows_once_in_the_order_taken(self, shown):
        assert shown.total_measurements == 4
        assert [(m["measurement_name"], m["step_retry"]) for m in shown.measurements] == [
            ("z_first", 0),
            ("a_second", 0),
            ("z_first", 1),
            ("a_second", 1),
        ]

    def test_html_report_states_why_a_step_failed(self, shown, tmp_path):
        html = generate_report(shown, tmp_path / "r.html", fmt="html").read_text()
        assert "DMM did not answer" in html

    def test_csv_report_tells_attempts_apart_and_json_is_unchanged(self, shown, tmp_path):
        rows = generate_report(shown, tmp_path / "r.csv", fmt="csv").read_text().splitlines()
        assert "vector_index,step_retry,vector_retry" in rows[0]
        assert ",3.4485," in rows[1]
        report = json.loads(generate_report(shown, tmp_path / "r.json", fmt="json").read_text())
        assert not {"retry", "step_retry", "vector_retry"} & set(report["measurements"][0])


class _Tables(HTMLParser):
    """The text of each table of a page, row by row and cell by cell."""

    def __init__(self, html: str) -> None:
        super().__init__()
        self.tables: list[list[list[str]]] = []
        self._cell: list[str] | None = None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.tables.append([])
        elif tag == "tr":
            self.tables[-1].append([])
        elif tag in ("td", "th"):
            self._cell = []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None:
            self.tables[-1][-1].append(" ".join("".join(self._cell).split()))
            self._cell = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def test_html_report_of_a_run_with_a_sweep_and_a_retry(tmp_path):
    def vector(index, load, outcome, *, retry=0):
        reading = Measurement(
            name="vout", value=3.3, unit="V", limit_low=3.2, limit_high=3.4, outcome=outcome
        )
        return TestVector(
            index=index,
            retry=retry,
            inputs={"load": load},
            outcome=outcome,
            measurements=[reading],
        )

    started = datetime.now(UTC)

    def step(name, outcome, *vectors, retry=0):
        return TestStep(
            name=name,
            step_path=name,
            outcome=outcome,
            retry=retry,
            started_at=started,
            vectors=list(vectors),
        )

    recorded = Measurement(
        name="i_idle", value=0.042, unit="A", limit_high=0.05, outcome=Outcome.DONE
    )
    run = TestRun(
        run_id=uuid4(),
        started_at=started,
        uut=UUT(uut_serial_number="SN-SWEEP"),
        station_definition="bench",
        outcome=Outcome.FAILED,
        steps=[
            step(
                "test_load",
                Outcome.FAILED,
                vector(0, 0.5, Outcome.PASSED),
                vector(1, 1.0, Outcome.FAILED),
            ),
            step("test_load", Outcome.PASSED, vector(1, 1.0, Outcome.PASSED, retry=1), retry=1),
            step("test_empty", Outcome.SKIPPED),
            step("test_idle", Outcome.DONE, TestVector(measurements=[recorded])),
        ],
    )
    path = ParquetBackend(data_dir=resolve_data_dir()).save_test_run(
        run, instrument_records=[{"role": "scope", "connected": False}]
    )
    with RunStore() as store:
        store.notify_new_run(path)

    data = load_run_data(str(run.run_id))
    html = generate_report(data, tmp_path / "r.html", fmt="html").read_text()
    tables = _Tables(html).tables

    assert tables[0] == [
        ["Step", "Measurement", "Value", "Units", "Conditions", "Limit", "Outcome"],
        ["test_load", "vout", "3.300", "V", "load=0.5", "3.2 to 3.4", "passed"],
        ["test_load", "vout", "3.300", "V", "load=1", "3.2 to 3.4", "failed"],
        ["test_load", "vout", "3.300", "V", "load=1, retry 1", "3.2 to 3.4", "passed"],
        ["test_idle", "i_idle", "0.042000", "A", "", "<= 0.05 (not judged)", "done"],
    ]
    _, steps, instruments = tables
    assert [row[:2] for row in steps[1:]] == [
        ["test_load", "failed"],
        ["test_load, retry 1", "passed"],
        ["test_empty", "skipped"],
        ["test_idle", "done"],
    ]
    assert instruments[1] == ["scope", "not connected"]
    # The word stays beside the colour.
    for word in ("failed", "passed", "done", "skipped"):
        assert outcome_css(word) in html
    # Grey fill: ran, nothing judged. Grey outline: did not run (Y326).
    assert outcome_css("done") != outcome_css("skipped")


def test_a_running_run_and_step_say_running(tmp_path, monkeypatch):
    from testerkit.analysis.steps_query import StepRow, StepsQuery

    started = datetime.now(UTC)
    rows = [
        StepRow(run_id="r", step_index=0, step_name="test_now", started_at=started),
        StepRow(run_id="r", step_index=1, step_name="test_later"),
    ]
    monkeypatch.setattr(StepsQuery, "list_for_run", lambda *_a, **_k: rows)
    monkeypatch.setattr(StepsQuery, "list_vectors_for_run", lambda *_a, **_k: [])
    notes = core._load_step_notes("r", str(resolve_data_dir()), run_ended=False)
    assert [n["outcome"] for n in notes] == ["running", "not_started"]

    over = core._load_step_notes("r", str(resolve_data_dir()), run_ended=True)
    assert [n["outcome"] for n in over] == ["aborted", "not_started"]

    data = ReportData(run_id="r", started_at=started.isoformat(), step_notes=notes)
    html = generate_report(data, tmp_path / "r.html", fmt="html").read_text()
    assert ">running</span>" in html.split("<h2>")[0]
