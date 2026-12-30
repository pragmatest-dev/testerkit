"""Station templates and a profile's ``stations:`` list at run start (L3c-18, Y167).

A station file with no instance facts (no ``hostname:``, no ``resource_name:``) that another
station file builds on is a template: it is not selectable and not counted by the "only one
station" pick. A profile's ``stations:`` list is an error only when no station can be
detected; a station that is detected but not in the list is still an error (Y90).
"""

from __future__ import annotations

import socket
import textwrap
from pathlib import Path
from types import SimpleNamespace

import pytest

from testerkit.config_errors import ConfigError
from testerkit.pytest_plugin.helpers import select_station
from testerkit.store import scan_stations, station_templates
from testerkit.ui.shared.services import discover_launchable_stations

pytest_plugins = ["pytester"]

_INI = textwrap.dedent(
    """
    [pytest]
    addopts = -p no:testerkit -p testerkit.pytest_plugin
    asyncio_default_fixture_loop_scope = function
    """
)


def _station(root: Path, name: str, text: str) -> Path:
    path = root / "stations" / f"{name}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


class TestTemplatesAreNotSelectable:
    @pytest.fixture
    def project(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(socket, "gethostname", lambda: "this-host")
        return tmp_path

    @staticmethod
    def _config(root: Path) -> SimpleNamespace:
        return SimpleNamespace(
            stash=pytest.Stash(),
            getoption=lambda name, default=None: default,
            rootpath=root,
            invocation_params=SimpleNamespace(dir=root),
        )

    def test_a_base_only_template_and_one_real_station_selects_the_real_one(
        self, project: Path
    ) -> None:
        _station(project, "family", "name: Family\n")
        real = _station(project, "bench_a", "name: A\nbase: family\nhostname: elsewhere\n")

        assert select_station(self._config(project)) == (real, "the only station definition")

    def test_a_template_is_not_listed_among_the_stations_nothing_selects(
        self, project: Path
    ) -> None:
        _station(project, "family", "name: Family\n")
        _station(project, "bench_a", "name: A\nbase: family\n")
        _station(project, "bench_b", "name: B\nbase: family\n")

        with pytest.raises(ConfigError) as info:
            select_station(self._config(project))

        assert "2 station definitions found (bench_a, bench_b)" in str(info.value)

    def test_the_launch_list_leaves_templates_out(self, project: Path) -> None:
        _station(project, "family", "name: Family\n")
        _station(project, "bench_a", "name: A\nbase: family\nhostname: elsewhere\n")

        assert [s.id for s in discover_launchable_stations(scan_stations())] == ["bench_a"]

    def test_naming_a_template_with_station_is_refused(self, project: Path) -> None:
        _station(project, "family", "name: Family\n")
        _station(project, "bench_a", "name: A\nbase: family\nhostname: elsewhere\n")
        config = self._config(project)
        config.getoption = (
            lambda name, default=None: "family" if name == "--station-definition" else default
        )

        with pytest.raises(ConfigError) as info:
            select_station(config)

        assert "family" in str(info.value)
        assert "template" in str(info.value)

    def test_naming_a_real_station_with_station_still_selects_it(self, project: Path) -> None:
        _station(project, "family", "name: Family\n")
        real = _station(project, "bench_a", "name: A\nbase: family\nhostname: elsewhere\n")
        config = self._config(project)
        config.getoption = (
            lambda name, default=None: "bench_a" if name == "--station-definition" else default
        )

        assert select_station(config) == (real, "--station-definition")

    def test_a_base_station_with_only_a_location_is_selectable(self, project: Path) -> None:
        family = _station(project, "family", "name: Family\nlocation: Lab A\n")
        _station(project, "bench_a", "name: A\nbase: family\n")

        assert station_templates([family, project / "stations/bench_a.yaml"]) == set()

    def test_a_base_station_with_a_role_serial_pin_is_selectable(self, project: Path) -> None:
        family = _station(
            project, "family", "name: Family\ninstruments:\n  dmm: {type: dmm, serial_number: S1}\n"
        )
        _station(project, "bench_a", "name: A\nbase: family\n")

        assert station_templates([family, project / "stations/bench_a.yaml"]) == set()

    def test_a_base_with_a_hostname_stays_selectable(self, project: Path) -> None:
        family = _station(project, "family", "name: Family\nhostname: elsewhere\n")
        _station(project, "bench_a", "name: A\nbase: family\n")

        with pytest.raises(ConfigError) as info:
            select_station(self._config(project))

        assert "2 station definitions found (bench_a, family)" in str(info.value)
        assert family.exists()

    def test_a_base_with_a_resource_name_stays_selectable(self, project: Path) -> None:
        _station(
            project,
            "family",
            "name: Family\ninstruments:\n  dmm: {type: dmm, resource_name: 'GPIB0::1::INSTR'}\n",
        )
        _station(project, "bench_a", "name: A\nbase: family\n")

        with pytest.raises(ConfigError, match="2 station definitions found"):
            select_station(self._config(project))

    def test_a_file_nothing_builds_on_is_selectable_even_with_no_facts(self, project: Path) -> None:
        only = _station(project, "starter", "name: Starter\n")

        assert select_station(self._config(project)) == (only, "the only station definition")

    def test_a_template_never_wins_a_hostname_match(self, project: Path) -> None:
        _station(project, "family", "name: Family\n")
        real = _station(project, "bench_a", "name: A\nbase: family\nhostname: this-host\n")
        _station(project, "bench_b", "name: B\nbase: family\n")

        assert select_station(self._config(project)) == (real, "hostname this-host")


def _project(pytester: pytest.Pytester, profile_stations: str, stations: dict[str, str]) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_ok="def test_a():\n    pass\n")
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    (pytester.path / "profiles").mkdir(exist_ok=True)
    (pytester.path / "profiles" / "p.yaml").write_text(f"stations: {profile_stations}\n")
    for name, text in stations.items():
        _station(pytester.path, name, text)


def _output(result: pytest.RunResult) -> str:
    return result.stdout.str() + result.stderr.str()


class TestAProfilesStationsList:
    def test_it_runs_when_hostname_detection_finds_a_listed_station(
        self, pytester: pytest.Pytester
    ) -> None:
        _project(
            pytester,
            "[bench_a]",
            {
                "bench_a": f"name: A\nhostname: {socket.gethostname()}\n",
                "bench_b": "name: B\n",
            },
        )

        result = pytester.runpytest("--test-profile=p")

        assert result.ret == pytest.ExitCode.OK, _output(result)

    def test_it_errors_naming_the_list_when_no_station_is_found(
        self, pytester: pytest.Pytester
    ) -> None:
        _project(pytester, "[bench_a]", {})

        result = pytester.runpytest("--test-profile=p")

        assert result.ret == pytest.ExitCode.USAGE_ERROR
        output = _output(result)
        assert "no station can be detected" in output
        assert "the profile's `stations:` lists ['bench_a']" in output
        assert "Traceback" not in output

    def test_it_names_the_list_when_several_stations_and_nothing_selects(
        self, pytester: pytest.Pytester
    ) -> None:
        _project(pytester, "[bench_a]", {"bench_a": "name: A\n", "bench_b": "name: B\n"})

        result = pytester.runpytest("--test-profile=p")

        assert result.ret == pytest.ExitCode.USAGE_ERROR
        output = _output(result)
        assert "2 station definitions found (bench_a, bench_b)" in output
        assert "the profile's `stations:` lists ['bench_a']" in output

    def test_a_detected_station_that_is_not_in_the_list_still_errors(
        self, pytester: pytest.Pytester
    ) -> None:
        _project(
            pytester,
            "[bench_a]",
            {"bench_a": "name: A\n", "bench_b": f"name: B\nhostname: {socket.gethostname()}\n"},
        )

        result = pytester.runpytest("--test-profile=p")

        assert result.ret == pytest.ExitCode.USAGE_ERROR
        output = _output(result)
        assert "station 'bench_b' is not in the `stations:` list of the profile" in output
        assert "['bench_a']" in output

    def test_a_profile_without_a_list_and_no_station_is_unchanged(
        self, pytester: pytest.Pytester
    ) -> None:
        pytester.makeini(_INI)
        pytester.makepyfile(test_ok="def test_a():\n    pass\n")
        (pytester.path / "testerkit.yaml").write_text("name: demo\n")
        (pytester.path / "profiles").mkdir(exist_ok=True)
        (pytester.path / "profiles" / "p.yaml").write_text("description: p\n")

        result = pytester.runpytest("--test-profile=p")

        assert result.ret == pytest.ExitCode.OK, _output(result)
