"""D28 P1b — the station's UTC offset and zone name are captured at run start.

`station_utc_offset_minutes` (east positive, -720..+840) comes from the RUN's own
`started_at`; `station_timezone` (IANA name) is a label that is nulled on any failure or when
its offset at `started_at` disagrees with the recorded offset. A station YAML `timezone:`
overrides the OS for both. Pure Python: no daemon, no data dir.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError

from testerkit.data.events import RunStarted
from testerkit.data.models import UUT, TestRun
from testerkit.execution import run_scope as run_scope_module
from testerkit.execution.metadata import build_run_metadata
from testerkit.execution.run_scope import RunScope
from testerkit.models.station import StationDefinition
from testerkit.pytest_plugin import _emit_run_start_events

# 2026-11-01: America/Los_Angeles falls back from PDT (-420) to PST (-480) at 09:00 UTC.
_BEFORE_SWITCH = datetime(2026, 11, 1, 8, 30, tzinfo=UTC)
_AFTER_SWITCH = datetime(2026, 11, 1, 10, 30, tzinfo=UTC)


@pytest.fixture
def os_zone(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    """Set the process (OS) time zone for a test; restored afterwards."""

    def _set(name: str) -> None:
        monkeypatch.setenv("TZ", name)
        time.tzset()

    yield _set
    monkeypatch.undo()
    time.tzset()


def test_offset_is_taken_from_the_given_instant_not_from_now(os_zone: Any) -> None:
    os_zone("America/Los_Angeles")
    assert run_scope_module.station_time_at(_BEFORE_SWITCH, None)[0] == -420
    assert run_scope_module.station_time_at(_AFTER_SWITCH, None)[0] == -480


def test_offset_sign_east_is_positive(os_zone: Any) -> None:
    os_zone("Asia/Kathmandu")
    assert run_scope_module.station_time_at(_BEFORE_SWITCH, None)[0] == 345
    os_zone("Asia/Kolkata")
    assert run_scope_module.station_time_at(_BEFORE_SWITCH, None)[0] == 330
    os_zone("Pacific/Kiritimati")  # the most easterly zone, +14:00
    assert run_scope_module.station_time_at(_BEFORE_SWITCH, None)[0] == 840


def test_name_comes_from_tzlocal_when_its_offset_agrees(
    os_zone: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    os_zone("America/Los_Angeles")
    monkeypatch.setattr(run_scope_module, "get_localzone_name", lambda: "America/Los_Angeles")
    assert run_scope_module.station_time_at(_BEFORE_SWITCH, None) == (-420, "America/Los_Angeles")
    assert run_scope_module.station_time_at(_AFTER_SWITCH, None) == (-480, "America/Los_Angeles")


def test_name_is_nulled_when_its_offset_disagrees_and_the_offset_is_kept(
    os_zone: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    os_zone("America/Los_Angeles")
    monkeypatch.setattr(run_scope_module, "get_localzone_name", lambda: "Asia/Tokyo")
    assert run_scope_module.station_time_at(_BEFORE_SWITCH, None) == (-420, None)


def test_name_is_nulled_when_tzlocal_fails_or_names_an_unknown_zone(
    os_zone: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    os_zone("America/Los_Angeles")

    def _boom() -> str:
        raise RuntimeError("no zone configured")

    monkeypatch.setattr(run_scope_module, "get_localzone_name", _boom)
    assert run_scope_module.station_time_at(_BEFORE_SWITCH, None) == (-420, None)
    monkeypatch.setattr(run_scope_module, "get_localzone_name", lambda: "Not/AZone")
    assert run_scope_module.station_time_at(_BEFORE_SWITCH, None) == (-420, None)


def test_yaml_override_wins_over_the_os_zone(os_zone: Any) -> None:
    os_zone("Asia/Tokyo")
    assert run_scope_module.station_time_at(_BEFORE_SWITCH, "America/Los_Angeles") == (
        -420,
        "America/Los_Angeles",
    )
    assert run_scope_module.station_time_at(_AFTER_SWITCH, "America/Los_Angeles") == (
        -480,
        "America/Los_Angeles",
    )
    assert run_scope_module.station_time_at(_AFTER_SWITCH, "Asia/Kathmandu") == (
        345,
        "Asia/Kathmandu",
    )


def test_run_scope_records_the_offset_of_its_own_started_at(os_zone: Any) -> None:
    os_zone("Asia/Kathmandu")
    scope = RunScope(uut_serial="SN-P1B-1", station_definition=None)
    run = scope.test_run
    expected = run_scope_module.station_time_at(run.started_at, None)
    assert (run.station_utc_offset_minutes, run.station_timezone) == expected
    assert run.station_utc_offset_minutes == 345


def test_run_scope_yaml_timezone_sets_both_fields(os_zone: Any) -> None:
    os_zone("Asia/Tokyo")
    scope = RunScope(
        uut_serial="SN-P1B-2", station_definition=None, station_timezone="Asia/Kathmandu"
    )
    assert scope.test_run.station_utc_offset_minutes == 345
    assert scope.test_run.station_timezone == "Asia/Kathmandu"


def test_station_config_timezone_is_validated_by_zoneinfo() -> None:
    assert (
        StationDefinition(id="s", name="S", timezone="Asia/Kathmandu").timezone == "Asia/Kathmandu"
    )
    assert StationDefinition(id="s", name="S").timezone is None
    with pytest.raises(ValidationError, match="timezone"):
        StationDefinition(id="s", name="S", timezone="Mars/Olympus_Mons")


def test_run_metadata_carries_the_station_yaml_timezone(tmp_path: Path) -> None:
    config = StationDefinition(id="s", name="S", timezone="Asia/Kathmandu")
    meta = build_run_metadata(
        uut_serial="SN-P1B-3", station_definition="s", station_config=config, project_dir=tmp_path
    )
    assert meta["station_timezone"] == "Asia/Kathmandu"
    bare = build_run_metadata(uut_serial="SN", station_definition=None, project_dir=tmp_path)
    assert bare["station_timezone"] is None


@pytest.mark.parametrize("minutes", [-720, 0, 345, 840])
def test_offset_in_range_is_accepted(minutes: int) -> None:
    assert TestRun(uut=UUT(uut_serial_number="x"), station_utc_offset_minutes=minutes)
    assert RunStarted(session_id=uuid4(), run_id=uuid4(), station_utc_offset_minutes=minutes)


@pytest.mark.parametrize("minutes", [-721, 841])
def test_offset_beyond_range_is_rejected(minutes: int) -> None:
    with pytest.raises(ValidationError):
        TestRun(uut=UUT(uut_serial_number="x"), station_utc_offset_minutes=minutes)
    with pytest.raises(ValidationError):
        RunStarted(session_id=uuid4(), run_id=uuid4(), station_utc_offset_minutes=minutes)


def test_run_started_event_carries_both_fields_run_only() -> None:
    scope = RunScope(
        uut_serial="SN-P1B-4", station_definition=None, station_timezone="Asia/Kathmandu"
    )
    emitted: list[Any] = []
    scope.event_log = SimpleNamespace(emit=emitted.append)  # type: ignore[assignment]
    _emit_run_start_events(scope)
    (event,) = [e for e in emitted if isinstance(e, RunStarted)]
    assert event.station_utc_offset_minutes == 345
    assert event.station_timezone == "Asia/Kathmandu"
