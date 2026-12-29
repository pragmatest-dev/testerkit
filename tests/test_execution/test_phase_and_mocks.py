"""Whether mock instruments are on, however they were switched (CLI, environment, project),
and the one value an execution and a ``connect()`` read (Y283)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pyarrow as pa
import pyarrow.ipc as ipc
import pytest

from testerkit import connect
from testerkit.config_errors import ConfigError
from testerkit.connect import StationConnection
from testerkit.data.data_dir import resolve_data_dir
from testerkit.pytest_plugin.helpers import mocks_active


class TestMocksActive:
    def test_helper_returns_true_when_cli_flag_set(self) -> None:
        from types import SimpleNamespace
        from typing import cast

        from testerkit.pytest_plugin.helpers import mocks_active as _mocks_active

        config = cast(
            "pytest.Config",
            SimpleNamespace(stash=pytest.Stash(), getoption=lambda _name, default=None: True),
        )
        assert _mocks_active(config) is True

    def test_helper_returns_false_when_no_mock_flag_set(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """``--no-mock-instruments`` overrides env var and YAML default."""
        from types import SimpleNamespace
        from typing import cast

        from testerkit.pytest_plugin.helpers import mocks_active as _mocks_active

        monkeypatch.setenv("TESTERKIT_MOCK_INSTRUMENTS", "1")  # env says yes
        config = cast(
            "pytest.Config",
            SimpleNamespace(stash=pytest.Stash(), getoption=lambda _name, default=None: False),
        )
        assert _mocks_active(config) is False  # CLI explicit False wins

    def test_helper_returns_true_when_env_var_set(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from types import SimpleNamespace
        from typing import cast

        from testerkit.pytest_plugin.helpers import mocks_active as _mocks_active

        monkeypatch.setenv("TESTERKIT_MOCK_INSTRUMENTS", "1")
        # CLI flag unset (None) → env wins
        config = cast(
            "pytest.Config",
            SimpleNamespace(stash=pytest.Stash(), getoption=lambda _name, default=None: default),
        )
        assert _mocks_active(config) is True

    def test_helper_returns_false_by_default(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from types import SimpleNamespace
        from typing import cast

        from testerkit.pytest_plugin.helpers import mocks_active as _mocks_active

        monkeypatch.delenv("TESTERKIT_MOCK_INSTRUMENTS", raising=False)
        # CLI flag unset, env unset → falls through to project YAML (False by default).
        config = cast(
            "pytest.Config",
            SimpleNamespace(stash=pytest.Stash(), getoption=lambda _name, default=None: default),
        )
        assert _mocks_active(config) is False

    def test_no_longer_references_usage_error(self) -> None:
        """Sanity check: the fixture source doesn't still call UsageError."""
        import inspect

        from testerkit.pytest_plugin import mock_instruments
        from testerkit.pytest_plugin.helpers import mocks_active as _mocks_active

        fixture_src = inspect.getsource(mock_instruments)
        helper_src = inspect.getsource(_mocks_active)
        assert "UsageError" not in fixture_src
        assert "UsageError" not in helper_src
        assert "get_sequence_test_phase" not in fixture_src


# The value a run passes on to what it starts.
_PASSED_ON = "_TESTERKIT_MOCK_INSTRUMENTS"


def _worker(flag: bool | None = None) -> pytest.Config:
    config = SimpleNamespace(
        stash=pytest.Stash(), workerinput={}, getoption=lambda _name, default=None: flag
    )
    return cast("pytest.Config", config)


class TestOneValuePerExecution:
    def test_a_worker_takes_the_runs_value_not_its_own_reading(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv(_PASSED_ON, "1")

        assert mocks_active(_worker(flag=False)) is True

    def test_a_worker_that_was_passed_no_value_is_refused(self) -> None:
        with pytest.raises(ConfigError, match="passed on no value"):
            mocks_active(_worker())


@pytest.fixture
def mocked_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "stations").mkdir()
    (tmp_path / "stations" / "bench.yaml").write_text(
        "instruments:\n  psu: {type: psu, driver: no_such_module.Supply, resource_name: A}\n"
    )
    (tmp_path / "testerkit.yaml").write_text("name: demo\nmock_instruments: true\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TESTERKIT_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("TESTERKIT_MOCK_INSTRUMENTS", raising=False)
    monkeypatch.delenv("_TESTERKIT_PROJECT_FOLDER", raising=False)
    return tmp_path


_DATA = resolve_data_dir()  # the suite's own, read before a test changes folder


def _log_path(station: StationConnection) -> Path:
    assert station.event_log is not None and station.event_log.path is not None
    return station.event_log.path


def _session_value(path: Path) -> bool:
    table = ipc.open_stream(pa.OSFile(str(path), "rb")).read_all()
    events = [json.loads(row.as_py()) for row in table.column("json")]
    return next(e for e in events if e["event_type"] == "session.started")["mock_instruments"]


class TestConnect:
    def test_takes_the_projects_mock_instruments(self, mocked_project: Path) -> None:
        with connect("bench", data_dir=_DATA) as station:
            station.instrument("psu")  # the driver doesn't exist: only a mock connects
            path = _log_path(station)

        assert _session_value(path) is True

    def test_takes_the_default_profiles_value(self, mocked_project: Path) -> None:
        (mocked_project / "testerkit.yaml").write_text("name: demo\ndefault_profile: sim\n")
        (mocked_project / "profiles").mkdir()
        (mocked_project / "profiles" / "sim.yaml").write_text("mock_instruments: true\n")

        with connect("bench", data_dir=_DATA) as station:
            path = _log_path(station)

        assert _session_value(path) is True

    def test_an_argument_wins_over_the_settings(self, mocked_project: Path) -> None:
        with connect("bench", data_dir=_DATA, mock=False) as station:
            path = _log_path(station)

        assert _session_value(path) is False

    def test_in_a_run_takes_the_runs_value(
        self, mocked_project: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv(_PASSED_ON, "0")

        with connect("bench", data_dir=_DATA) as station:
            path = _log_path(station)

        assert _session_value(path) is False

    def test_in_a_run_a_different_value_is_refused(
        self, mocked_project: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv(_PASSED_ON, "1")
        station = connect("bench", data_dir=_DATA, mock=False)

        with pytest.raises(ConfigError, match="differs from this run's mock_instruments, True"):
            station.instrument("psu")
        assert station.event_log is None
