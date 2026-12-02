"""Store-level fixes from the L5 review: type advisory and ``instrument new`` names."""

from __future__ import annotations

from pathlib import Path

import pytest

import testerkit.store as store
from testerkit.config_errors import ConfigError
from testerkit.models.station import StationInstrumentConfig


def test_unknown_types_load_the_definitions_once(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []

    def fake_known(*, project_root: Path | None = None) -> set[str]:
        calls.append(1)
        return {"dmm", "gizmo"}

    monkeypatch.setattr(store, "_known_catalog_types", fake_known)
    roles = {
        "a": StationInstrumentConfig(type="gizmo", mock=True),
        "b": StationInstrumentConfig(type="widgit", mock=True),
        "c": StationInstrumentConfig(type="wodget", mock=True),
        "d": StationInstrumentConfig(type="dmm", mock=True),
    }

    notes = store.check_instrument_types(roles)

    assert len(calls) == 1
    assert [n.split(":")[0] for n in notes] == ["instruments.b", "instruments.c"]


def test_known_types_load_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*, project_root: Path | None = None) -> set[str]:
        raise AssertionError("definitions loaded for known types")

    monkeypatch.setattr(store, "_known_catalog_types", boom)

    assert store.check_instrument_types({"a": StationInstrumentConfig(type="dmm", mock=True)}) == []


@pytest.mark.parametrize("name", ["../stations/x", "sub/dir/x", "a b", ".hidden"])
def test_instrument_new_refuses_a_name_that_is_not_a_plain_id(tmp_path: Path, name: str) -> None:
    with pytest.raises(ConfigError, match="plain instrument id"):
        store.copy_instrument_template("generic_dmm", name, project_root=tmp_path)
    assert not (tmp_path / "stations").exists()


def test_instrument_new_copies_a_plain_id(tmp_path: Path) -> None:
    target = store.copy_instrument_template("generic_dmm", "bench-dmm_1", project_root=tmp_path)

    assert target == tmp_path / "instruments" / "bench-dmm_1.yaml"
    assert target.exists()
