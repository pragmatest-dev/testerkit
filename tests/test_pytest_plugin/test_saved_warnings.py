"""Each warning of TesterKit in a run is saved as ``warning.raised`` (Y324).

No pytest run and no daemon here: the capture is driven with a stand-in event log.
"""

from __future__ import annotations

import ast
import json
import sys
import threading
import warnings
from collections.abc import Iterator
from contextlib import contextmanager
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from uuid import UUID, uuid4

import pytest
from click.testing import CliRunner
from fastapi import FastAPI
from fastapi.testclient import TestClient

import testerkit
from testerkit.analysis.runs_query import RunsQuery
from testerkit.api import schemas
from testerkit.api.app import create_api_router
from testerkit.api.schemas import RunWarning
from testerkit.cli import main
from testerkit.config_errors import ConfigWarning, show_config_warning, warn
from testerkit.data.event_store import EventStore
from testerkit.data.events import WarningRaised
from testerkit.execution._state import push_current_step, reset_current_step
from testerkit.execution.site_runner import SiteRunner
from testerkit.mcp.tools import runs_tool
from testerkit.pytest_plugin import saved_warnings
from testerkit.pytest_plugin.saved_warnings import RunWarnings, capturing
from testerkit.reports.core import ReportData, generate_report
from testerkit.ui.pages.events.list import event_rows
from testerkit.ui.shared.services import get_run_warnings, warnings_text
from tests.polling import wait_until
from tests.test_execution.inner_run import INI, run_pytest
from tests.test_execution.test_sequence_run import write_project

pytest_plugins = ["pytester"]


def _run_scope(emit) -> SimpleNamespace:
    return SimpleNamespace(
        event_log=SimpleNamespace(emit=emit),
        session_id=uuid4(),
        test_run=SimpleNamespace(run_id=uuid4()),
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
    assert all(e.run_id == scope.test_run.run_id for e in events)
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


class _Structure(HTMLParser):
    """The headings and classed blocks of a page, in order, and what each heading is inside."""

    def __init__(self) -> None:
        super().__init__()
        self.marks: list[str] = []
        self.inside: dict[str, list[str]] = {}
        self._open: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "div" and dict(attrs).get("class") == "summary-bar":
            self.marks.append("summary")
        if tag not in ("meta", "br", "img", "input", "link", "hr"):
            self._open.append(tag)

    def handle_endtag(self, tag: str) -> None:
        assert self._open and self._open[-1] == tag, f"</{tag}> closes {self._open[-1:]}"
        self._open.pop()

    def handle_data(self, data: str) -> None:
        if self._open and self._open[-1] == "h2":
            self.marks.append(data.strip())
            self.inside[data.strip()] = self._open[:-1]


def test_reports_and_the_events_table_show_the_text_with_its_step(tmp_path: Path) -> None:
    saved = RunWarning(message="dmm: calibration past due", step_path="test_rail", step_index=0)
    data = ReportData(run_id="abc", warnings=[saved])
    report = generate_report(data, tmp_path / "r.json", fmt="json")
    assert json.loads(report.read_text())["warnings"] == [saved.model_dump()]
    html = generate_report(data, tmp_path / "r.html", fmt="html").read_text()
    assert "dmm: calibration past due" in html
    page = _Structure()
    page.feed(html)
    assert page.marks[: page.marks.index("Measurements") + 1] == [
        "summary",
        "Warnings",
        "Measurements",
    ]
    assert page.inside["Warnings"] == page.inside["Measurements"]
    event = {"event_type": "warning.raised", **saved.model_dump()}
    assert event_rows([event])[0]["summary"] == "test_rail: dmm: calibration past due"


def test_warnings_that_cannot_be_read_leave_the_run_view_whole(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unreachable(**kwargs: object) -> None:
        raise OSError("no events service")

    monkeypatch.setattr(schemas, "EventStore", unreachable)
    assert schemas.load_run_warnings(str(uuid4())) == []


def test_a_test_that_takes_a_warning_keeps_it_from_the_run(monkeypatch) -> None:
    """With a warnings list for each context, ``showwarning`` still sees what a test takes."""
    logs = [object()]
    monkeypatch.setattr(saved_warnings, "_warnings_log", lambda: logs[-1])

    def body(start) -> None:
        start()
        warn("shown")
        logs.append(object())  # as ``pytest.warns`` does
        warn("taken")
        logs.pop()

    assert _saved(body) == [("shown", None, None)]


@pytest.mark.skipif(sys.version_info < (3, 14), reason="context-aware warnings came in 3.14")
def test_python_still_has_the_name_the_warnings_list_is_read_by() -> None:
    """``saved_warnings`` reads it under ``-X context_aware_warnings``; it has no public name."""
    get_context = getattr(warnings, "_get_context", None)
    assert get_context is not None and hasattr(get_context(), "log")


def _handed_over(before: list[str], after: list[str]) -> tuple[list[str], list[WarningRaised]]:
    """What the sites are handed, and what the parent saves in the session, of the warnings it
    gives *before* the sites start and *after*."""
    events: list[WarningRaised] = []
    run_warnings = RunWarnings()
    for text in before:
        run_warnings.note(text)
    stash = {saved_warnings.RUN_WARNINGS_KEY: run_warnings}
    config = cast(pytest.Config, SimpleNamespace(stash=stash))
    log = SimpleNamespace(event_log=None, emit=events.append)
    env = saved_warnings.hand_to_sites(config, log, uuid4())
    for text in after:
        run_warnings.note(text)
    run_warnings.close()
    handed = env.get(saved_warnings.PARENT_WARNINGS_ENV, "[]")
    assert len(handed) <= 30_000
    return json.loads(handed), events


def test_the_parents_later_warnings_are_saved_without_a_run() -> None:
    handed, events = _handed_over(["early", "twice"], ["late", "twice", "late"])
    assert handed == ["early", "twice"]
    assert [(e.message, e.run_id, e.step_path) for e in events] == [
        ("late", None, None),
        ("twice", None, None),
    ]


def test_what_does_not_fit_in_an_environment_variable_is_saved_in_the_session() -> None:
    before = [f"{n} " + "x" * 1000 for n in range(40)]
    handed, events = _handed_over([*before, "short"], [])
    assert handed[0].startswith("0 ") and handed[-1] == "short"
    assert [e.message for e in events] == [t for t in before if t not in handed]
    assert events


_TWO_SITES = {
    "instruments/acme_m1.yaml": "manufacturer: Acme\nmodel: M1\ntype: dmm\n",
    "stations/bench.yaml": (
        "instruments:\n  dmm:\n    definition: acme_m1\n    driver: drivers.Dmm\n"
        "    resource_name: R1\n"
    ),
    "fixtures/two.yaml": (
        "stations: [bench]\n"
        "connections:\n  vout: {instrument_role: dmm, instrument_channel: '1'}\n"
        "sites:\n  - name: left\n  - name: right\n"
    ),
}


def test_the_parent_saves_what_it_warns_of_after_the_sites_started(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The parent of two sites, with the sites themselves left out: they are processes."""
    handed: list[str] = []

    def no_sites(self: SiteRunner, child_cmd: list[str], env: dict[str, str], **kwargs: Any):
        handed.extend(json.loads(env[saved_warnings.PARENT_WARNINGS_ENV]))
        warn("after the sites started")
        return {}

    monkeypatch.setattr(SiteRunner, "run", no_sites)
    pytester.makeini(INI)
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    (pytester.path / "drivers.py").write_text(_CLOSE_FAILS)
    for name, text in _TWO_SITES.items():
        (pytester.path / name).parent.mkdir(exist_ok=True)
        (pytester.path / name).write_text(text)
    pytester.makeconftest(
        "from testerkit.config_errors import warn\nwarn('before the sites started')\n"
    )
    (pytester.path / "test_x.py").write_text("def test_x(dmm):\n    pass\n")
    session_id = str(uuid4())
    with pytest.MonkeyPatch.context() as env:
        env.setenv("_TESTERKIT_SESSION_ID", session_id)
        run_pytest(
            pytester,
            "--station-definition=bench",
            "--fixture-definition=two",
            "--uut-serial-numbers=a,b",
        )
    events = EventStore.get_shared().events(
        session_id=UUID(session_id), event_type="warning.raised"
    )
    saved = [e["message"] for e in events]
    assert "before the sites started" in handed
    assert "before the sites started" not in saved
    assert "after the sites started" in saved
    # The shared instrument is disconnected after the sites have ended.
    assert [t for t in saved if "cleanup" in t and "the cable is out" in t], saved
    assert not any(e.get("run_id") for e in events)
    shown = CliRunner().invoke(
        main, ["events", "--session-id", session_id, "--event-type", "warning.raised"]
    )
    assert shown.output.count("warning.raised") == len(saved)


def _events(session_id: str) -> list[tuple[str, str | None]]:
    """What the runs of the session saved: each text and its step."""
    events = EventStore.get_shared().events(
        session_id=UUID(session_id), event_type="warning.raised"
    )
    assert all(e["run_id"] for e in events)
    return [(e["message"], e.get("step_path")) for e in events]


def _inner(pytester: pytest.Pytester, *args: str) -> str:
    """Run the written project in this process; its session id."""
    session_id = str(uuid4())
    with pytest.MonkeyPatch.context() as env:
        env.setenv("_TESTERKIT_SESSION_ID", session_id)
        result = run_pytest(pytester, f"--uut-serial-number={uuid4().hex}", *args)
    assert result.ret == pytest.ExitCode.OK, result.stdout.str()
    print(result.stdout.str())
    return session_id


_STEPS = """\
import pytest

from testerkit.config_errors import warn


@pytest.fixture
def rig():
    warn("rig setup")
    yield
    warn("rig teardown")


class TestPower:
    def test_efficiency(self, rig, verify, load):
        warn("in the body")
        verify("v_rail", 9.0)

    def test_flaky(self, verify, tries=[]):
        warn("in a retried body")
        tries.append(1)
        assert len(tries) > 1


@pytest.fixture
def no_record():
    warn("before a skip in setup")
    pytest.skip("no rig")


def test_left_out(no_record):
    pass
"""

_SEQUENCE = """\
limits:
  v_rail: {low: 0, high: 100}
steps:
  - name: power
    test: "tests/test_rail.py::TestPower::test_efficiency"
    sweeps: [{load: [1, 2, 3]}]
    limits: {v_drop: {high: 1}}
  - name: flaky
    test: "tests/test_rail.py::TestPower::test_flaky"
    retry: {max_retries: 1}
  - name: left_out
    test: "tests/test_rail.py::test_left_out"
"""


def test_each_step_saves_a_warning_once_over_its_vectors_and_retries(
    pytester: pytest.Pytester,
) -> None:
    write_project(pytester, _SEQUENCE, sequence_id="s", test_src=_STEPS)
    saved = _events(_inner(pytester, "--sequence=s"))
    by_text: dict[str, list[str | None]] = {}
    for text, path in saved:
        by_text.setdefault(text.partition(": step ")[2] or text, []).append(path)
    power, flaky = by_text["in the body"][0], by_text["in a retried body"][0]
    assert (power, flaky) == ("power", "flaky")
    assert by_text["in the body"] == [power]
    assert by_text["rig setup"] == [power] and by_text["rig teardown"] == [power]
    assert by_text["in a retried body"] == [flaky]
    (unused,) = [text for text in by_text if "was not used" in text]
    assert by_text[unused] == [power]
    # A step that never reached its body still has a record, and its setup warning with it.
    assert by_text["before a skip in setup"] == ["left_out"]


_CLOSE_FAILS = """\
class Dmm:
    manufacturer = "Acme"
    model = "M1"
    serial = "SN-1"

    def __init__(self, resource_name=""):
        pass

    def disconnect(self):
        raise OSError("the cable is out")
"""


def test_a_fixtures_warnings_inside_a_class_are_the_tests(pytester: pytest.Pytester) -> None:
    pytester.makeini(INI)
    pytester.makepyfile(
        test_x="""
        import pytest
        from testerkit.config_errors import warn

        @pytest.fixture
        def rig():
            warn("rig setup")
            yield
            warn("rig teardown")

        class TestPower:
            def test_efficiency(self, rig):
                pass
        """
    )
    path = "TestPower/test_efficiency"
    assert _events(_inner(pytester)) == [("rig setup", path), ("rig teardown", path)]


def test_an_instrument_that_fails_to_close_at_the_end_is_in_the_run(
    pytester: pytest.Pytester,
) -> None:
    pytester.makeini(INI)
    (pytester.path / "drivers.py").write_text(_CLOSE_FAILS)
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    (pytester.path / "instruments").mkdir()
    (pytester.path / "instruments" / "acme_m1.yaml").write_text(
        "manufacturer: Acme\nmodel: M1\ntype: dmm\n"
    )
    (pytester.path / "stations").mkdir()
    (pytester.path / "stations" / "bench.yaml").write_text(
        "instruments:\n  dmm:\n    definition: acme_m1\n    driver: drivers.Dmm\n"
        "    resource_name: R1\n"
    )
    (pytester.path / "test_x.py").write_text("def test_x(dmm):\n    pass\n")
    saved = _events(_inner(pytester, "--station-definition=bench"))
    assert [t for t, _ in saved if "cleanup" in t and "the cable is out" in t], saved


def test_a_run_shows_its_warnings_and_a_sites_run_has_its_parents(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two real sites are two processes; what the parent hands each is read here."""
    monkeypatch.setenv(saved_warnings.PARENT_WARNINGS_ENV, json.dumps(["from the parent"]))
    pytester.makeini(INI)
    pytester.makepyfile(
        test_x="""
        from testerkit.config_errors import warn

        def test_rail():
            warn("low battery")
        """
    )
    session_id = _inner(pytester)
    assert _events(session_id) == [("from the parent", None), ("low battery", "test_rail")]

    def ended() -> str | None:
        with RunsQuery() as runs:
            rows = [r for r in runs.list_recent(limit=20) if r.session_id == session_id]
        return rows[0].run_id if rows else None

    run_id = wait_until(ended, timeout=30.0, what="the run")
    expected = ["from the parent", "low battery"]
    app = FastAPI()
    app.include_router(create_api_router())
    answer = TestClient(app).get(f"/api/runs/{run_id}").json()
    assert [w["message"] for w in answer["warnings"]] == expected
    assert answer["warnings"][1]["step_path"] == "test_rail"
    tool = runs_tool(action="get", run_id=run_id)
    assert [w["message"] for w in tool["run"]["warnings"]] == expected
    shown = CliRunner().invoke(main, ["show", run_id])
    assert "Warnings:\n  from the parent\n  test_rail: low battery" in shown.output
    assert warnings_text(len(get_run_warnings([run_id]))) == "2 warnings"
