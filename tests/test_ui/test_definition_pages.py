"""A part, an instrument and a fixture page show what their file says (#163)."""

from __future__ import annotations

from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing.user_interaction import UserInteraction
from nicegui.testing.user_simulation import user_simulation

from testerkit.ui.shared.components import value_words

_MAIN = Path(__file__).parent / "definition_pages_main.py"


def test_a_band_shows_each_value_and_accuracy_with_its_unit() -> None:
    band = {"when": {"temperature": 85}, "low": 3.2, "high": 3.4, "nominal": 3.3}
    assert value_words(band, "V") == "at temperature 85 · low 3.2 V · nominal 3.3 V · high 3.4 V"
    signal = {"range": {"low": 0, "high": 10}, "accuracy": {"pct_reading": 1, "absolute": 0.1}}
    assert value_words(signal, "V") == "0–10 V · accuracy ±1% of reading ±0.1 V"


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    for rel, text in {
        "testerkit.yaml": "name: demo\n",
        "parts/p1.yaml": (
            "name: P1\npart_number: PN1\npins:\n  VOUT: {designator: U1.5}\ncharacteristics:\n"
            "  rail:\n    function: dc_voltage\n    direction: output\n    unit: V\n"
            "    pin: VOUT\n    bands:\n      - {low: 3.2, nominal: 3.3, high: 3.4}\n"
        ),
        "instruments/meter.yaml": (
            "name: Meter\nmanufacturer: Acme\nmodel: M1\ntype: dmm\n"
            "capabilities:\n  - function: dc_voltage\n"
            "    direction: input\n    signals:\n"
            "      voltage: {range: {low: 0, high: 10, unit: V}}\n"
            "    channels: ['1']\n"
            "  - function: dc_voltage\n"
            "    direction: input\n    signals:\n"
            "      voltage: {range: {low: 0, high: 300, unit: V}}\n"
            "    channels: ['2']\n"
        ),
        "fixtures/two.yaml": (
            "name: Two\nsites:\n"
            "  - {name: left, connections: {a: {instrument_role: dmm, uut_pin: VOUT}}}\n"
            "  - {name: right, connections: {a: {instrument_role: dmm, uut_pin: VOUT}}}\n"
        ),
    }.items():
        path = tmp_path / rel
        path.parent.mkdir(exist_ok=True)
        path.write_text(text)
    return tmp_path


@pytest.mark.parametrize(
    "address, shown",
    [
        ("/parts/p1#Characteristics", ["rail", "low 3.2 V · nominal 3.3 V · high 3.4 V"]),
        ("/instruments/meter", ["Meter", "Capabilities"]),
        ("/fixtures/two", ["Sites", "left, right"]),
    ],
)
async def test_the_page_shows_what_the_file_says(
    project: Path, address: str, shown: list[str]
) -> None:
    async with user_simulation(main_file=_MAIN) as user:
        await user.open(address)
        for text in shown:
            await user.should_see(text, retries=50)


def test_a_band_shows_a_condition_of_one_value_or_a_list() -> None:
    when = {"frequency": {"value": 50.0, "unit": "Hz"}, "load": {"values": [50.0, 600.0]}}
    assert value_words({"when": when}) == "at frequency 50 Hz, load 50, 600"


async def test_two_capabilities_of_one_function_each_show_their_own_range(project: Path) -> None:
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/instruments/meter")
        await user.should_see(kind=ui.table, retries=50)
        (table,) = user.find(kind=ui.table).elements
        assert [r["channels"] for r in table.rows] == ["1", "2"]
        for row, high in zip(table.rows, ("10", "300"), strict=True):
            UserInteraction(user, {table}, None).trigger("rowClick", [None, row, 0])
            await user.should_see(f"0.0–{high}.0 V", retries=50)
