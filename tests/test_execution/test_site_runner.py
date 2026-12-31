"""Tests for subprocess-based parallel site execution."""

import json
import sys
from types import SimpleNamespace
from typing import cast
from uuid import uuid4

import pytest
from _pytest.config import Config
from _pytest.terminal import TerminalReporter
from pytest import Session

from testerkit.data.models import UUT
from testerkit.execution.site_runner import (
    SiteResult,
    SiteRunner,
    _open_shared_driver,
    _report_site_results,
    orchestrator_session_id,
)
from testerkit.execution.sites import ResolvedSite
from testerkit.models.station import StationInstrumentConfig
from testerkit.pytest_plugin.helpers import SESSION_ID_KEY


def _make_sites() -> list[ResolvedSite]:
    """Create two resolved sites for testing."""
    return [
        ResolvedSite(site_index=0),
        ResolvedSite(site_index=1),
    ]


def _make_uuts() -> dict[int, UUT]:
    return {
        0: UUT(uut_serial_number="SN001"),
        1: UUT(uut_serial_number="SN002"),
    }


class TestWorkersCarryTheLaunchSession:
    """Y218 (84), (97): every site's worker has the session the launcher gave the run."""

    def test_workers_inherit_the_launch_session(self, monkeypatch):
        launch = uuid4()
        monkeypatch.setenv("_TESTERKIT_SESSION_ID", str(launch))
        fake_session = SimpleNamespace(stash={})
        session_id = orchestrator_session_id(cast(Session, fake_session))
        assert session_id == launch

        runner = SiteRunner(_make_sites(), _make_uuts(), session_id=session_id)
        script = "import os, json; print(json.dumps(os.environ.get('_TESTERKIT_SESSION_ID')))"
        results = runner.run([sys.executable, "-c", script])
        for site_index in (0, 1):
            assert json.loads(results[site_index].output_lines[0]) == str(launch)

    def test_without_a_launcher_the_stashed_session_is_used(self, monkeypatch):
        monkeypatch.delenv("_TESTERKIT_SESSION_ID", raising=False)
        stashed = uuid4()
        fake_session = SimpleNamespace(stash={SESSION_ID_KEY: stashed})
        assert orchestrator_session_id(cast(Session, fake_session)) == stashed

    def test_a_malformed_launch_session_is_skipped(self, monkeypatch):
        monkeypatch.setenv("_TESTERKIT_SESSION_ID", "not-a-uuid")
        stashed = uuid4()
        fake_session = SimpleNamespace(stash={SESSION_ID_KEY: stashed})
        assert orchestrator_session_id(cast(Session, fake_session)) == stashed


class TestSiteRunnerExecution:
    """SiteRunner spawns subprocesses with correct env vars."""

    def test_runs_both_sites(self):
        sites = _make_sites()
        uuts = _make_uuts()
        runner = SiteRunner(sites, uuts)

        cmd = [sys.executable, "-c", "import os; print(os.environ.get('_TESTERKIT_SITE_INDEX'))"]
        results = runner.run(cmd)

        assert len(results) == 2
        assert results[0].outcome == "passed"
        assert results[1].outcome == "passed"

    def test_each_site_gets_correct_env_vars(self):
        sites = _make_sites()
        uuts = _make_uuts()
        runner = SiteRunner(sites, uuts)

        script = (
            "import os, json; print(json.dumps({"
            "'site': os.environ.get('_TESTERKIT_SITE_INDEX'),"
            "'serial': os.environ.get('TESTERKIT_UUT_SERIAL_NUMBER'),"
            "'count': os.environ.get('_TESTERKIT_SITE_COUNT'),"
            "'session': os.environ.get('_TESTERKIT_SESSION_ID')"
            "}))"
        )
        cmd = [sys.executable, "-c", script]
        results = runner.run(cmd)

        import json

        for site_index in (0, 1):
            result = results[site_index]
            assert result.outcome == "passed"
            assert len(result.output_lines) >= 1
            data = json.loads(result.output_lines[0])
            assert data["site"] == str(site_index)
            assert data["serial"] == uuts[site_index].uut_serial_number
            assert data["count"] == "2"
            assert data["session"] == str(runner.session_id)

    def test_shared_session_id(self):
        sites = _make_sites()
        uuts = _make_uuts()
        session_id = uuid4()
        runner = SiteRunner(sites, uuts, session_id=session_id)

        script = "import os; print(os.environ.get('_TESTERKIT_SESSION_ID'))"
        cmd = [sys.executable, "-c", script]
        results = runner.run(cmd)

        for site_index in (0, 1):
            assert results[site_index].output_lines[0] == str(session_id)

    def test_pass_outcome_on_success(self):
        sites = _make_sites()
        uuts = _make_uuts()
        runner = SiteRunner(sites, uuts)

        cmd = [sys.executable, "-c", "pass"]
        results = runner.run(cmd)

        assert results[0].outcome == "passed"
        assert results[0].returncode == 0

    def test_fail_outcome_on_error(self):
        sites = _make_sites()
        uuts = _make_uuts()
        runner = SiteRunner(sites, uuts)

        # site 1 exits with error
        script = (
            "import os, sys; sys.exit(1 if os.environ.get('_TESTERKIT_SITE_INDEX') == '1' else 0)"
        )
        cmd = [sys.executable, "-c", script]
        results = runner.run(cmd)

        assert results[0].outcome == "passed"
        assert results[1].outcome == "failed"
        assert results[1].returncode == 1

    def test_captures_stdout(self):
        sites = _make_sites()
        uuts = _make_uuts()
        runner = SiteRunner(sites, uuts)

        cmd = [sys.executable, "-c", "print('hello from site')"]
        results = runner.run(cmd)

        assert "hello from site" in results[0].output_lines


class TestSiteRunnerValidation:
    """Input validation."""

    def test_empty_sites_raises(self):
        with pytest.raises(ValueError, match="At least one site"):
            SiteRunner([], {})

    def test_missing_uut_raises(self):
        sites = _make_sites()
        with pytest.raises(ValueError, match="Missing UUT identity"):
            SiteRunner(
                sites,
                {0: UUT(uut_serial_number="SN001")},  # site 1 missing
            )

    def test_extra_env_vars_passed(self):
        sites = _make_sites()
        uuts = _make_uuts()
        runner = SiteRunner(sites, uuts)

        script = "import os; print(os.environ.get('MY_CUSTOM_VAR', 'not_set'))"
        cmd = [sys.executable, "-c", script]
        results = runner.run(cmd, env={"MY_CUSTOM_VAR": "hello"})

        assert results[0].output_lines[0] == "hello"


class TestParentFinalLineCountsSites:
    """The parent's own pytest line counts the sites by outcome (not "no tests ran")."""

    @staticmethod
    def _final_line(results: dict[int, SiteResult]) -> str:
        config = Config.fromdictargs({}, [])
        try:
            reporter = TerminalReporter(config)
            session = SimpleNamespace(
                testsfailed=0,
                config=SimpleNamespace(
                    pluginmanager=SimpleNamespace(get_plugin=lambda _name: reporter)
                ),
            )
            _report_site_results(session, results)
            parts, _color = reporter.build_summary_stats_line()
        finally:
            config._ensure_unconfigure()  # puts back what parsing the config set
        return ", ".join(text for text, _ in parts)

    def test_passing_sites(self):
        results = {
            0: SiteResult(0, "passed", 0, ["==== 1 passed in 0.5s ===="]),
            1: SiteResult(1, "passed", 0, ["==== 1 passed in 0.6s ===="]),
        }
        assert self._final_line(results) == "2 sites: 2 passed"

    def test_failing_site_counts_failed_and_passed(self):
        results = {
            0: SiteResult(0, "passed", 0, ["==== 1 passed in 0.5s ===="]),
            1: SiteResult(1, "failed", 1, ["==== 1 failed in 0.6s ===="]),
        }
        assert self._final_line(results) == "2 sites: 1 passed, 1 failed"


class _SharedDriver:
    def __init__(self, resource_name: str) -> None:
        self.resource_name = resource_name


def test_shared_instrument_uses_the_driver_its_definition_names(monkeypatch):
    definition = SimpleNamespace(driver=f"{__name__}._SharedDriver")
    monkeypatch.setattr("testerkit.instruments.pool.resolve_catalog_ref", lambda ref: definition)
    role = StationInstrumentConfig(type="chamber", definition="chamber_a", resource_name="SIM::1")
    _record, driver = _open_shared_driver("chamber", role)
    assert isinstance(driver, _SharedDriver)
