"""Saving a part from the edit page keeps its fields and a ``base:`` child sparse (L2 follow-up)."""

from __future__ import annotations

from pathlib import Path

import pytest

from testerkit.store import get_part, read_yaml
from testerkit.ui.shared import services

_FAMILY = """\
name: Family
part_number: FAM-1
driver: drivers.board.Board
pins:
  VOUT: {designator: A1, type: signal}
  GND: {designator: A2, type: ground}
characteristics:
  vout:
    function: dc_voltage
    direction: output
    unit: V
    pin: VOUT
    bands:
      - value: 3.3
        accuracy: {pct_reading: 3.0}
"""

_CHILD = """\
name: Child
base: family
revision: B
"""


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "parts").mkdir()
    (tmp_path / "parts" / "family.yaml").write_text(_FAMILY)
    (tmp_path / "parts" / "child.yaml").write_text(_CHILD)
    return tmp_path


def _save_as_the_edit_page_does(part_id: str, **changes: object) -> None:
    part = next(p for p in services.discover_parts() if p["id"] == part_id)
    data = {
        "id": part["id"],
        "name": part["name"],
        "description": part["description"],
        "revision": part["revision"],
        "characteristics": part["characteristics"],
        "pins": part["pins"],
    } | changes
    services.save_part(part_id, data)


def test_save_a_part_with_characteristics(project: Path) -> None:
    _save_as_the_edit_page_does("family", name="Family 2")

    saved = get_part("family")
    assert saved is not None
    assert saved.name == "Family 2"
    assert saved.part_number == "FAM-1"
    assert saved.driver == "drivers.board.Board"
    assert (
        "resolved_pins"
        not in read_yaml(project / "parts" / "family.yaml")["characteristics"]["vout"]
    )


def test_save_keeps_the_child_sparse(project: Path) -> None:
    _save_as_the_edit_page_does("child", name="Child 2")

    own = read_yaml(project / "parts" / "child.yaml")
    assert own["name"] == "Child 2"
    assert own["base"] == "family"
    assert own["revision"] == "B"
    assert "pins" not in own
    assert "characteristics" not in own
    assert "driver" not in own
    resolved = get_part("child")
    assert resolved is not None
    assert set(resolved.characteristics) == {"vout"}


_PLAIN = """\
name: Plain
characteristics:
  vout:
    function: dc_voltage
    direction: output
    unit: V
    pin: VOUT
    bands:
      - when: {temperature: {low: 0, high: 50}}
        value: 3.3
pins:
  VOUT: {designator: A1, type: signal}
"""


def test_saving_an_untouched_part_writes_back_what_the_file_held(project: Path) -> None:
    path = project / "parts" / "plain.yaml"
    path.write_text(_PLAIN)
    before = read_yaml(path)

    _save_as_the_edit_page_does("plain")

    assert read_yaml(path) == before


def test_saving_a_change_writes_only_the_change(project: Path) -> None:
    path = project / "parts" / "plain.yaml"
    path.write_text(_PLAIN)
    before = read_yaml(path)

    _save_as_the_edit_page_does("plain", name="Plain 2")

    assert read_yaml(path) == before | {"name": "Plain 2"}
