"""Profile and fixture ``stations:`` lists against the chosen station (Y90, Y69, Y100).

Exercises ``validate_phase_wiring`` directly (the runner-neutral helper) and the
model rules for the two ``stations:`` keys. Pytest-end-to-end coverage of the
same flow is implicit in ``examples/07-profiles`` running green under mocks.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from testerkit.config_errors import ConfigError
from testerkit.execution.profiles import flatten_profile_chain, validate_phase_wiring
from testerkit.models.project import ProfileConfig, ProjectConfig
from testerkit.models.station import StationDefinition
from testerkit.models.test_config import FixtureDefinition
from testerkit.store import load_fixture, load_station, read_yaml


def _station(station_id: str = "bench_a", base: str | None = None) -> StationDefinition:
    return StationDefinition(id=station_id, name="Test Bench", base=base)


def _fixture(stations: list[str] | None = None) -> FixtureDefinition:
    return FixtureDefinition(id="fix", part_id="prod", stations=stations, connections={})


def _profile(stations: list[str] | None = None) -> ProfileConfig:
    return ProfileConfig(stations=stations)


class TestProfileStations:
    def test_listed_station_passes(self) -> None:
        validate_phase_wiring(_profile(["bench_a", "bench_b"]), _station(), None)

    def test_station_not_listed_names_station_and_list(self) -> None:
        with pytest.raises(ConfigError, match="bench_a") as info:
            validate_phase_wiring(_profile(["bench_b"]), _station(), None)
        assert "bench_b" in str(info.value)
        assert info.value.field == "stations"

    def test_omitted_list_allows_any_station(self) -> None:
        validate_phase_wiring(_profile(None), _station(), None)

    def test_empty_list_is_a_load_error(self) -> None:
        with pytest.raises(ValidationError, match="empty list"):
            ProfileConfig.model_validate({"stations": []})

    def test_old_key_errors_with_the_new_key(self) -> None:
        with pytest.raises(ValidationError, match="use `stations:`"):
            ProfileConfig.model_validate({"station_type": "bench"})


class TestFixtureStations:
    def test_listed_station_passes(self) -> None:
        validate_phase_wiring(None, _station(), _fixture(["bench_a"]))

    def test_station_not_listed_names_fixture_station_and_list(self) -> None:
        with pytest.raises(ConfigError, match="fixture 'fix'") as info:
            validate_phase_wiring(None, _station(), _fixture(["bench_b"]))
        assert "bench_a" in str(info.value)
        assert "bench_b" in str(info.value)

    def test_omitted_list_allows_any_station(self) -> None:
        validate_phase_wiring(None, _station(), _fixture(None))

    def test_empty_list_is_a_load_error(self, tmp_path: Path) -> None:
        path = tmp_path / "fixtures" / "fix.yaml"
        path.parent.mkdir()
        path.write_text("part_id: prod\nstations: []\n")
        with pytest.raises(ConfigError, match="empty list") as info:
            load_fixture(path)
        assert info.value.file == path

    def test_old_key_errors_with_the_new_key(self) -> None:
        with pytest.raises(ValidationError, match="use `stations:`"):
            FixtureDefinition.model_validate({"id": "fix", "station_types": ["bench"]})

    def test_profile_and_fixture_are_both_checked(self) -> None:
        with pytest.raises(ConfigError, match="the profile"):
            validate_phase_wiring(_profile(["bench_b"]), _station(), _fixture(["bench_a"]))
        with pytest.raises(ConfigError, match="fixture 'fix'"):
            validate_phase_wiring(_profile(["bench_a"]), _station(), _fixture(["bench_b"]))


class TestBaseChild:
    """A station that builds on a listed definition with ``base:`` counts."""

    @pytest.fixture
    def project(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        stations = tmp_path / "stations"
        stations.mkdir()
        (stations / "family.yaml").write_text("name: Family\n")
        (stations / "mid.yaml").write_text("name: Mid\nbase: family\n")
        (stations / "leaf.yaml").write_text("name: Leaf\nbase: mid\n")
        monkeypatch.chdir(tmp_path)
        return tmp_path

    def test_child_of_a_listed_base_passes_for_profile_and_fixture(self, project: Path) -> None:
        leaf = load_station(project / "stations" / "leaf.yaml")
        assert read_yaml(project / "stations" / "leaf.yaml")["base"] == "mid"

        validate_phase_wiring(_profile(["mid"]), leaf, _fixture(["family"]))

    def test_unrelated_list_still_fails(self, project: Path) -> None:
        leaf = load_station(project / "stations" / "leaf.yaml")

        with pytest.raises(ConfigError, match="leaf"):
            validate_phase_wiring(_profile(["other"]), leaf, None)

    def test_base_does_not_count_the_other_way(self, project: Path) -> None:
        family = load_station(project / "stations" / "family.yaml")

        with pytest.raises(ConfigError, match="family"):
            validate_phase_wiring(_profile(["leaf"]), family, None)


class TestNoStation:
    def test_no_profile_no_station_no_fixture(self) -> None:
        validate_phase_wiring(profile=None, station_config=None, fixture_config=None)

    def test_lists_without_a_chosen_station_check_nothing(self) -> None:
        validate_phase_wiring(_profile(["bench_a"]), None, _fixture(["bench_a"]))


class TestProfileCascade:
    """Profile cascade merges stations / fixture last-wins."""

    def test_child_overrides_parent_stations(self) -> None:
        project = ProjectConfig(
            name="test",
            profiles={
                "parent": ProfileConfig(description="base", stations=["parent_bench"]),
                "child": ProfileConfig(extends="parent", stations=["child_bench"]),
            },
        )
        merged = flatten_profile_chain("child", project)
        assert merged.stations == ["child_bench"]

    def test_child_inherits_parent_stations_when_unset(self) -> None:
        project = ProjectConfig(
            name="test",
            profiles={
                "parent": ProfileConfig(description="base", stations=["parent_bench"]),
                "child": ProfileConfig(extends="parent"),
            },
        )
        merged = flatten_profile_chain("child", project)
        assert merged.stations == ["parent_bench"]

    def test_child_inherits_parent_fixture_when_unset(self) -> None:
        project = ProjectConfig(
            name="test",
            profiles={
                "parent": ProfileConfig(description="base", fixture="parent_fix"),
                "child": ProfileConfig(extends="parent"),
            },
        )
        merged = flatten_profile_chain("child", project)
        assert merged.fixture == "parent_fix"
