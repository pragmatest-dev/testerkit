"""A bad role on the New-station page leaves no station file behind (L1-10)."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from testerkit.store import get_station
from testerkit.ui.shared import services


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_failed_role_creates_no_file(project: Path) -> None:
    with pytest.raises(ValidationError):
        services.create_station("bench", "Bench", instruments_data={"dmm": {"bogus_key": 1}})

    assert not (project / "stations" / "bench.yaml").exists()


def test_valid_roles_are_saved_with_the_station(project: Path) -> None:
    result = services.create_station(
        "bench", "Bench", instruments_data={"dmm": {"type": "dmm", "mock": True}}
    )

    assert result is not None
    station = get_station("bench")
    assert station is not None
    assert station.instruments["dmm"].mock is True


def test_existing_id_still_returns_none(project: Path) -> None:
    services.create_station("bench", "Bench")

    assert services.create_station("bench", "Again") is None
