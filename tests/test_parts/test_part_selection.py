"""Choosing a part file from ``--uut-part-number`` and ``--uut-revision`` (Y31, Y96)."""

from __future__ import annotations

from pathlib import Path

import pytest

from testerkit import store
from testerkit.config_errors import ConfigError
from testerkit.pytest_plugin import helpers
from testerkit.pytest_plugin.helpers import select_part
from testerkit.store import find_part

_BODY = """\
characteristics:
  vout:
    function: dc_voltage
    direction: output
    unit: V
    pin: VOUT
pins:
  VOUT: {designator: A1, type: signal}
"""


def _part(root: Path, name: str, *, part_number: str | None, revision: str | None) -> Path:
    parts = root / "parts"
    parts.mkdir(exist_ok=True)
    head = f"name: {name}\n"
    if part_number:
        head += f"part_number: {part_number}\n"
    if revision:
        head += f"revision: {revision}\n"
    path = parts / f"{name}.yaml"
    path.write_text(head + _BODY)
    return path


def _variant(root: Path, name: str, *, base: str, revision: str) -> Path:
    path = root / "parts" / f"{name}.yaml"
    path.write_text(f"name: {name}\nbase: {base}\nrevision: {revision}\n")
    return path


def test_a_variant_with_its_own_revision_is_selectable_by_number_and_revision(
    tmp_path: Path,
) -> None:
    _part(tmp_path, "family", part_number="BUCK-100", revision=None)
    variant = _variant(tmp_path, "buck_revb", base="family", revision="B")

    assert find_part("BUCK-100", "B", project_root=tmp_path) == variant


def test_an_exact_revision_match_beats_a_file_serving_every_revision(tmp_path: Path) -> None:
    family = _part(tmp_path, "family", part_number="BUCK-100", revision=None)
    variant = _variant(tmp_path, "buck_revb", base="family", revision="B")

    assert find_part("BUCK-100", "B", project_root=tmp_path) == variant
    assert find_part("BUCK-100", "C", project_root=tmp_path) == family


def test_two_revisions_and_no_revision_asked_names_uut_revision_as_the_fix(
    tmp_path: Path,
) -> None:
    _part(tmp_path, "w_a", part_number="WID-1", revision="A")
    _part(tmp_path, "w_b", part_number="WID-1", revision="B")

    with pytest.raises(ConfigError) as exc:
        find_part("WID-1", None, project_root=tmp_path)

    assert "--uut-revision" in (exc.value.fix or "")
    assert "A" in exc.value.problem
    assert "B" in exc.value.problem


def test_an_unknown_revision_names_the_part_number_and_the_revisions_found(
    tmp_path: Path,
) -> None:
    _part(tmp_path, "w_a", part_number="WID-1", revision="A")
    _part(tmp_path, "w_b", part_number="WID-1", revision="B")

    with pytest.raises(ConfigError) as exc:
        find_part("WID-1", "C", project_root=tmp_path)

    assert "WID-1" in exc.value.problem
    assert "'C'" in exc.value.problem
    assert "A, B" in exc.value.problem


def test_two_files_with_one_number_and_revision_still_error(tmp_path: Path) -> None:
    _part(tmp_path, "w_one", part_number="WID-1", revision="A")
    _part(tmp_path, "w_two", part_number="WID-1", revision="A")

    with pytest.raises(ConfigError) as exc:
        find_part("WID-1", "A", project_root=tmp_path)

    assert "w_two" in exc.value.problem


class _Config:
    """The two things ``select_part`` reads from a pytest config."""

    def __init__(self, root: Path, **options: str | None) -> None:
        self.rootpath = root
        self.invocation_params = type("Params", (), {"dir": root})()
        self._options = options

    def getoption(self, name: str) -> str | None:
        return self._options.get(name)


def test_choosing_a_part_reads_each_part_file_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)  # outside the repo, which is a project of its own
    _part(tmp_path, "w_a", part_number="WID-1", revision="A")
    _part(tmp_path, "w_b", part_number="WID-1", revision="B")
    _part(tmp_path, "other", part_number="OTH-1", revision=None)
    reads: list[Path] = []
    real_load = store.load_part

    def counting_load(path: Path):
        reads.append(path)
        return real_load(path)

    monkeypatch.setattr(store, "load_part", counting_load)
    monkeypatch.setattr(helpers, "load_part", counting_load)
    config = _Config(tmp_path, **{"--uut-part-number": "WID-1", "--uut-revision": "B"})

    choice = select_part(config)

    assert choice is not None
    assert choice[0].stem == "w_b"
    assert sorted(path.name for path in reads) == ["other.yaml", "w_a.yaml", "w_b.yaml"]


def test_an_unclaimed_number_is_none(tmp_path: Path) -> None:
    _part(tmp_path, "w_a", part_number="WID-1", revision="A")

    assert find_part("NOPE", None, project_root=tmp_path) is None
