"""The part's Stations page shows each station's band gaps and unchecked points (Y218 (31))."""

from __future__ import annotations

from pathlib import Path

import pytest
from nicegui.testing.user_simulation import user_simulation

from tests.test_api.test_match_api import (
    _BANDED_INSTRUMENT,
    _BANDED_PART,
    _BANDED_STATION,
    _GAP,
    _UNCHECKED,
)


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for folder, name, text in (
        ("parts", "banded.yaml", _BANDED_PART),
        ("instruments", "banded_dmm.yaml", _BANDED_INSTRUMENT),
        ("stations", "banded.yaml", _BANDED_STATION),
    ):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / name).write_text(text)
    monkeypatch.chdir(tmp_path)
    return tmp_path


async def test_gaps_and_unchecked_points_show_under_the_station(project: Path) -> None:
    main = Path(__file__).parent / "part_stations_page_main.py"
    async with user_simulation(main_file=main) as user:
        await user.open("/parts/banded/stations")
        await user.should_see("Gaps:", retries=50)
        await user.should_see("Can't check:")
        await user.should_see(_GAP)
        await user.should_see(_UNCHECKED)


async def test_a_capability_match_claims_no_readiness(project: Path) -> None:
    part = _BANDED_PART.split("    conditions:")[0]  # one characteristic, no band gap
    (project / "parts" / "banded.yaml").write_text(part)
    main = Path(__file__).parent / "part_stations_page_main.py"
    async with user_simulation(main_file=main) as user:
        await user.open("/parts/banded/stations")
        await user.should_see("Compatible Stations", retries=50)
        await user.should_not_see("Ready")
