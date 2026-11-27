"""Tests for the profile-station_type-fixture cross-check.

Exercises ``validate_phase_wiring`` directly (the runner-neutral
helper). Pytest-end-to-end coverage of the same flow is implicit in
``examples/07-profiles`` running green under mocks.
"""

from __future__ import annotations

import pytest

from testerkit.execution.profiles import ProfileError, validate_phase_wiring
from testerkit.models.project import ProfileConfig
from testerkit.models.station import StationDefinition, StationInstrumentConfig
from testerkit.models.test_config import FixtureDefinition


def _station(**roles: str) -> StationDefinition:
    """Build a minimal mock station with the given role → type entries."""
    instruments = {
        role: StationInstrumentConfig(type=t, driver="drivers.test:Test", mock=True)
        for role, t in roles.items()
    }
    return StationDefinition(id="bench_test", name="Test Bench", instruments=instruments)


def _fixture(station_types: list[str] | None = None) -> FixtureDefinition:
    """Build a minimal fixture with optional station_types."""
    return FixtureDefinition(
        id="fix",
        part_id="prod",
        station_types=station_types or [],
        connections={},
    )


def _profile(station_type: str | None = None, fixture: str | None = None) -> ProfileConfig:
    return ProfileConfig(station_type=station_type, fixture=fixture)


class TestProfileFixtureCompatibility:
    def test_fixture_with_compatible_type_passes(self) -> None:
        validate_phase_wiring(
            profile=_profile(station_type="lab_bench"),
            station_config=_station(),
            fixture_config=_fixture(["lab_bench", "dev_bench"]),
        )

    def test_fixture_with_incompatible_types_raises(self) -> None:
        with pytest.raises(ProfileError, match="dev_bench"):
            validate_phase_wiring(
                profile=_profile(station_type="lab_bench"),
                station_config=_station(),
                fixture_config=_fixture(["dev_bench"]),
            )

    def test_fixture_with_empty_station_types_skips_check(self) -> None:
        # Empty station_types list = "any station" — cross-check skipped.
        validate_phase_wiring(
            profile=_profile(station_type="lab_bench"),
            station_config=_station(),
            fixture_config=_fixture([]),
        )


class TestNoOpCases:
    def test_no_profile_no_station_no_fixture(self) -> None:
        validate_phase_wiring(profile=None, station_config=None, fixture_config=None)

    def test_profile_without_station_type_skips_check(self) -> None:
        validate_phase_wiring(
            profile=_profile(),
            station_config=_station(),
            fixture_config=_fixture(["dev_bench"]),
        )


class TestProfileCascade:
    """Profile cascade should merge station_type / fixture last-wins."""

    def test_child_overrides_parent_station_type(self) -> None:
        from testerkit.execution.profiles import flatten_profile_chain
        from testerkit.models.project import ProjectConfig

        project = ProjectConfig(
            name="test",
            profiles={
                "parent": ProfileConfig(description="base", station_type="parent_type"),
                "child": ProfileConfig(extends="parent", station_type="child_type"),
            },
        )
        merged = flatten_profile_chain("child", project)
        assert merged.station_type == "child_type"

    def test_child_inherits_parent_fixture_when_unset(self) -> None:
        from testerkit.execution.profiles import flatten_profile_chain
        from testerkit.models.project import ProjectConfig

        project = ProjectConfig(
            name="test",
            profiles={
                "parent": ProfileConfig(description="base", fixture="parent_fix"),
                "child": ProfileConfig(extends="parent"),
            },
        )
        merged = flatten_profile_chain("child", project)
        assert merged.fixture == "parent_fix"
