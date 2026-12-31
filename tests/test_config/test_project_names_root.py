"""Project ``condition_names:`` / ``units:`` come from the project root, not the cwd (L2-10a).

Y99: a prefixed form of a declared or shipped unit needs no declaration; a bad project
entry is reported on the project file.
"""

from __future__ import annotations

import textwrap
from collections.abc import Callable
from pathlib import Path

import pytest

from testerkit.config_errors import ConfigError
from testerkit.models.capability import Capability, SpecBand, band_matches
from testerkit.store import get_part

_FAN_PART = textwrap.dedent(
    """
    name: Fan board
    part_number: FAN-1
    characteristics:
      speed:
        function: frequency
        direction: output
        unit: rpm
        pin: SPEED
        bands:
          - nominal: 3000
    pins:
      SPEED:
        designator: J1.1
        type: signal
    """
)


def _project(root: Path, extra: str = "units: {rpm: {quantity: frequency}}\n") -> None:
    (root / "parts").mkdir(parents=True)
    (root / "testerkit.yaml").write_text(f"name: p\n{extra}")
    (root / "parts" / "fan.yaml").write_text(_FAN_PART)


def test_a_part_loads_with_the_cwd_outside_the_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tmp_path / "project"
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    _project(project)
    monkeypatch.chdir(elsewhere)
    part = get_part("fan", project_root=project)
    assert part is not None
    assert part.characteristics["speed"].unit == "rpm"


def test_the_cwd_inside_the_project_finds_the_project_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    use_project_root: Callable[[Path | None], None],
) -> None:
    _project(tmp_path)
    (tmp_path / "tests").mkdir()
    use_project_root(None)  # no project chosen: the working directory's project applies
    monkeypatch.chdir(tmp_path / "tests")
    cap = Capability.model_validate({"function": "frequency", "direction": "output", "unit": "rpm"})
    assert cap.unit == "rpm"


def test_a_part_under_a_project_uses_that_projects_units_whatever_the_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tmp_path / "project"
    other = tmp_path / "other"
    _project(project)
    _project(other, extra="")  # another project that declares no rpm
    monkeypatch.chdir(other)
    assert get_part("fan", project_root=project) is not None
    with pytest.raises(ConfigError, match="unknown unit 'rpm'"):
        get_part("fan", project_root=other)


def test_a_prefixed_unit_needs_no_declaration(
    tmp_path: Path, use_project_root: Callable[[Path | None], None]
) -> None:
    (tmp_path / "testerkit.yaml").write_text("name: p\ncondition_names:\n  ripple: {}\n")
    use_project_root(tmp_path)
    band = SpecBand.model_validate({"when": {"ripple": {"low": 1, "high": 5, "unit": "V"}}})
    # A bound in mV and one in V read in the one unit of their quantity.
    assert band_matches(band, {"ripple": 2})
    assert not band_matches(band, {"ripple": 2000})


def test_a_bad_project_dimension_is_reported_on_the_project_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _project(tmp_path, extra="condition_names:\n  fan_speed: {unit: furlong}\n")
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ConfigError) as info:
        get_part("fan", project_root=tmp_path)
    error = info.value
    assert error.file is not None and error.file.name == "testerkit.yaml"
    assert error.field == "condition_names.fan_speed.unit"
