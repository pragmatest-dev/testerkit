"""A live push of wire version 2, read as version 3."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from testerkit.data.live_channels import LiveChannelDescriptor
from testerkit.data.live_rows import LIVE_WIRE_VERSION, LivePush, RunRow, StepRow, VectorRow
from testerkit.data.old_names import upgrade_live_push
from testerkit.data.read_models import InputRow, MeasurementRow, OutputRow

# Made by the code that wrote wire version 2.
_WIRE_2 = Path(__file__).parent / "golden" / "live_push_wire2.json"
_ROWS = {
    "vectors": VectorRow,
    "measurements": MeasurementRow,
    "inputs": InputRow,
    "outputs": OutputRow,
}


def _wire_2() -> dict[str, Any]:
    return json.loads(_WIRE_2.read_text())


def test_a_01_a_push_of_wire_2_has_only_the_fields_of_wire_3() -> None:
    push = upgrade_live_push(_wire_2())

    assert push["v"] == LIVE_WIRE_VERSION
    assert set(push["header"]["run"]) <= set(RunRow.model_fields)
    seen = set()
    for doc in push["upserts"]:
        assert doc["v"] == LIVE_WIRE_VERSION
        if doc.get("step"):
            assert set(doc["step"]) <= set(StepRow.model_fields)
        for name, model in _ROWS.items():
            if doc.get(name):
                seen.add(name)
                assert set(doc[name]) <= set(model.model_fields)
    assert seen == set(_ROWS)
    LivePush.model_validate(push)


def test_a_02_values_and_their_types_are_kept_under_the_new_names() -> None:
    old = _wire_2()
    push = upgrade_live_push(copy.deepcopy(old))

    def outputs(source: dict[str, Any]) -> dict[str, list[Any]]:
        return next(d["outputs"] for d in source["upserts"] if d.get("outputs"))

    before, after = outputs(old), outputs(push)
    assert after["value_float"] == before["value_double"]
    assert after["value_str"] == before["value_text"]
    assert after["value_datetime"] == before["value_timestamp"]
    types = dict(zip(after["name"], after["value_type"], strict=True))
    assert types["temp"] == "float"
    assert types["mode"] == "str"
    assert types["curve"] == "list[float]"
    assert types["codes"] == "list[int]"
    assert types["mixed"] == "list"
    assert push["header"]["run"]["duration_seconds"] == old["header"]["run"]["duration_s"]


def test_a_03_a_push_of_wire_3_is_returned_unchanged() -> None:
    push = upgrade_live_push(_wire_2())

    assert upgrade_live_push(copy.deepcopy(push)) == push


@pytest.mark.parametrize(
    ("old", "new"),
    [("scalar:float", "float"), ("array:float", "list[float]"), ("struct", "dict")],
)
def test_a_04_wire_3_refuses_a_value_type_word_of_0_7(old: str, new: str) -> None:
    said = f"has no value_type '{old}'; it is now '{new}'".replace("[", r"\[")
    push = upgrade_live_push(_wire_2())
    outputs = next(d["outputs"] for d in push["upserts"] if d.get("outputs"))
    outputs["value_type"][0] = old

    with pytest.raises(ValueError, match=said):
        LivePush.model_validate(push)
    with pytest.raises(ValueError, match=said):
        LiveChannelDescriptor(
            channel_id="c",
            session_id="s",
            hostname="h",
            instrument_role="dmm",
            value_type=old,
        )
