"""Each warning of TesterKit in a run is saved as ``warning.raised`` (Y324).

No pytest run and no daemon here: the capture is driven with a stand-in event log.
"""

from __future__ import annotations

import ast
import json
import threading
import warnings
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import testerkit
from testerkit.config_errors import ConfigWarning, show_config_warning, warn
from testerkit.data.events import WarningRaised
from testerkit.execution._state import push_current_step, reset_current_step
from testerkit.pytest_plugin.saved_warnings import RunWarnings, capturing
from testerkit.reports.core import ReportData, generate_report
from testerkit.ui.pages.events.list import event_rows


def _run_scope(emit) -> SimpleNamespace:
    return SimpleNamespace(
        event_log=SimpleNamespace(emit=emit),
        session_id=uuid4(),
        test_run=SimpleNamespace(id=uuid4()),
        current_step_index=3,
    )


@contextmanager
def _step(path: str | None) -> Iterator[None]:
    """The step a warning is raised in; ``None`` for outside one, though this test is a step."""
    token = push_current_step(SimpleNamespace(step_path=path) if path else None)
    try:
        yield
    finally:
        reset_current_step(token)


def _saved(body) -> list[tuple[str, str | None, int | None]]:
    """What a run saves of the warnings *body* raises; it starts when *body* calls ``start``."""
    events: list[WarningRaised] = []
    run_warnings = RunWarnings()
    scope = _run_scope(events.append)
    with _step(None), warnings.catch_warnings(), capturing(run_warnings):
        warnings.simplefilter("always")
        body(lambda: run_warnings.start(scope))
    run_warnings.close()
    assert all(e.run_id == scope.test_run.id for e in events)
    return [(e.message, e.step_path, e.step_index) for e in events]


def test_a_warning_is_saved_once_per_step_with_that_step() -> None:
    def body(start) -> None:
        warn("before the run")
        start()
        for path in ("test_a", "test_a", "test_b"):
            with _step(path):
                warn("twice", ConfigWarning)
        warn("outside a step")

    assert _saved(body) == [
        ("before the run", None, None),
        ("twice", "test_a", 3),
        ("twice", "test_b", 3),
        ("outside a step", None, None),
    ]


def test_only_testerkits_warnings_that_are_shown_are_saved() -> None:
    def body(start) -> None:
        start()
        warnings.warn("another library", stacklevel=1)
        warnings.filterwarnings("ignore", message="filtered")
        warn("filtered")
        with warnings.catch_warnings(record=True) as taken:
            warn("taken by a test")
        assert [str(w.message) for w in taken] == ["taken by a test"]
        warnings.filterwarnings("error", category=ConfigWarning)
        show_config_warning("shown although warnings are errors")

    assert _saved(body) == [("shown although warnings are errors", None, None)]


def test_a_warning_that_cannot_be_saved_stops_nothing() -> None:
    tried = threading.Event()

    def emit(event: WarningRaised) -> None:
        tried.set()
        warn("saving warned")  # raised by the writer itself: not saved again
        raise OSError("disk full")

    run_warnings = RunWarnings()
    run_warnings.start(_run_scope(emit))
    with warnings.catch_warnings(), capturing(run_warnings):
        warnings.simplefilter("always")
        warn("a warning")
        assert tried.wait(10)
    run_warnings.close()
    assert run_warnings.texts == ["a warning"]


def test_every_warning_of_testerkit_goes_through_one_function() -> None:
    package = Path(testerkit.__file__).parent
    elsewhere = []
    for path in package.rglob("*.py"):
        if path == package / "config_errors.py":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Attribute)
                and node.attr in ("warn", "warn_explicit")
                and isinstance(node.value, ast.Name)
                and node.value.id == "warnings"
            ) or (isinstance(node, ast.ImportFrom) and node.module == "warnings"):
                elsewhere.append(f"{path.relative_to(package)}:{node.lineno}")
    assert elsewhere == []


def test_reports_and_the_events_table_show_the_text_with_its_step(tmp_path: Path) -> None:
    saved = [{"message": "dmm: calibration past due", "step_path": "test_rail", "step_index": 0}]
    data = ReportData(run_id="abc", warnings=saved)
    report = generate_report(data, tmp_path / "r.json", fmt="json")
    assert json.loads(report.read_text())["warnings"] == saved
    html = generate_report(data, tmp_path / "r.html", fmt="html").read_text()
    assert "<h2>Warnings</h2>" in html and "dmm: calibration past due" in html
    event = {"event_type": "warning.raised", **saved[0]}
    assert event_rows([event])[0]["summary"] == "test_rail: dmm: calibration past due"
