"""The Results pass rate counts attempts only (#273), and no page says a station or an
instrument is ready without a check (#274)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.ui.pages.dashboard import _station_card
from testerkit.ui.pages.results.list import _render_stats
from testerkit.ui.shared import services
from testerkit.ui.shared.components import format_percent

_STATION_PAGE = Path(__file__).parent / "station_detail_page_main.py"


def _rows(*outcomes: str) -> list[dict]:
    return [{"outcome": outcome, "started": "", "started_ts": ""} for outcome in outcomes]


@pytest.mark.parametrize(
    ("outcomes", "rate"),
    [
        (("Passed", "Passed", "Failed", "Running", "Terminated"), "67%"),
        (("Running", "Terminated"), "—"),
    ],
)
async def test_the_pass_rate_counts_attempts(outcomes: tuple[str, ...], rate: str) -> None:
    def _page() -> None:
        _render_stats(ui.column(), _rows(*outcomes), len(outcomes))

    async with user_simulation(root=_page) as user:
        await user.open("/")
        await user.should_see(rate)
        await user.should_see("Total Runs")


async def test_a_station_card_claims_no_readiness() -> None:
    station = SimpleNamespace(id="bench", name="Bench", description="", location="")

    async with user_simulation(root=lambda: _station_card(station)) as user:
        await user.open("/")
        await user.should_see("Start Test")
        await user.should_not_see("Ready")


async def test_the_station_page_says_only_which_roles_are_mocked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "stations").mkdir()
    (tmp_path / "stations" / "bench.yaml").write_text(
        "name: Bench\ninstruments:\n"
        "  dmm:\n    type: dmm\n    driver: drivers.Dmm\n    resource_name: GPIB::1\n"
        "  psu:\n    type: psu\n    driver: drivers.Psu\n    mock: true\n"
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(services, "usage_stats_by", lambda _field: {})

    async with user_simulation(main_file=_STATION_PAGE) as user:
        await user.open("/stations/bench")
        await user.should_see("No runs from this station yet", retries=50)
        statuses = {
            row["name"]: row["status"]
            for table in user.find(ui.table).elements
            for row in table.rows
            if "status" in row
        }
        assert statuses == {"dmm": "", "psu": "Mocked"}
        await user.should_not_see("Ready")


@pytest.mark.parametrize(("part", "whole", "said"), [(22, 29, "76%"), (0, 3, "0%"), (0, 0, "—")])
def test_a_pass_rate_is_rounded(part: int, whole: int, said: str) -> None:
    assert format_percent(part, whole) == said
