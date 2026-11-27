"""The fixture designer's YAML has no ``id`` key — the file name is the id (N-2)."""

from __future__ import annotations

from testerkit.models.test_config import FixtureDefinition
from testerkit.ui.pages.designer.state import DesignerState


def test_fixture_yaml_preview_has_no_id_key_and_saves_with_the_file_name() -> None:
    state = DesignerState()
    state.fixture_id = "board_fixture_v1"
    state.connections = {"vout": {"uut_pin": "VOUT", "instrument": "dmm"}}

    data = state.to_fixture_yaml()

    assert "id" not in data["fixture"]
    fixture = FixtureDefinition.model_validate(
        {**data["fixture"], "id": state.fixture_id, "connections": data["connections"]}
    )
    assert fixture.id == "board_fixture_v1"
