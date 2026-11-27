"""A leftover ``stations/types/`` folder is one clear error (L1-9)."""

from __future__ import annotations

from pathlib import Path

import pytest

from testerkit.config_errors import ConfigError
from testerkit.store import list_stations

_FIX = "station types were removed"


def test_leftover_types_folder_is_one_clear_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "stations" / "types").mkdir(parents=True)
    (tmp_path / "stations" / "types" / "bench.yaml").write_text("name: Bench\nroles: x\n")
    (tmp_path / "stations" / "bench_01.yaml").write_text("name: Bench 1\n")

    with pytest.raises(ConfigError) as info:
        list_stations()

    text = str(info.value)
    assert _FIX in text
    assert "`base:`" in text
    assert "delete stations/types/" in text
