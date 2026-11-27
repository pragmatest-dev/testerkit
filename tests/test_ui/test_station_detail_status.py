"""The station detail page shows the last run from the Query API, never a fixed "Online" (L1-10)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from nicegui.testing.user_simulation import user_simulation

from testerkit.ui.shared import services

_MAIN = Path(__file__).parent / "station_detail_page_main.py"


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "stations").mkdir()
    (tmp_path / "stations" / "bench.yaml").write_text("name: Bench\n")
    monkeypatch.chdir(tmp_path)
    return tmp_path


async def test_no_runs_shows_an_honest_empty_state(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(services, "usage_stats_by", lambda _field: {})
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/stations/bench")
        await user.should_see("No runs from this station yet", retries=50)
        await user.should_not_see("Online")


async def test_last_run_comes_from_the_query_api(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stamp = datetime(2026, 11, 20, 9, 30, tzinfo=UTC)
    monkeypatch.setattr(
        services, "usage_stats_by", lambda _field: {"bench": {"runs": 3, "last_run": stamp}}
    )
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/stations/bench")
        await user.should_see("Last run", retries=50)
        await user.should_not_see("Online")
