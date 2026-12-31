"""Tests for range expansion utilities."""

import json
import re

import pytest
from pydantic import ValidationError

from testerkit.models.capability import InstrumentCapability
from testerkit.models.enums import Direction, MeasurementFunction
from testerkit.models.part import PartCharacteristic
from testerkit.utils.ranges import names_in, written_list


def expand_range(spec: str) -> list[str]:
    """The list a message shows for *spec*, of at most eight names."""
    return json.loads(written_list(names_in(spec)))


class TestNamesIn:
    """Tests for the names a range written as text stands for."""

    # === Named ranges (prefix[range]) ===

    def test_expand_prefix_range_simple(self):
        """GPIO[0:2] → GPIO0, GPIO1, GPIO2."""
        assert expand_range("GPIO[0:2]") == ["GPIO0", "GPIO1", "GPIO2"]

    def test_expand_prefix_range_larger(self):
        """GPIO[0:7] → 8 pins."""
        result = expand_range("GPIO[0:7]")
        assert len(result) == 8
        assert result[0] == "GPIO0"
        assert result[7] == "GPIO7"

    def test_expand_prefix_range_non_zero_start(self):
        """CH[1:4] → CH1, CH2, CH3, CH4."""
        assert expand_range("CH[1:4]") == ["CH1", "CH2", "CH3", "CH4"]

    def test_expand_prefix_range_non_contiguous(self):
        """GPIO[0,2,4:6] → GPIO0, GPIO2, GPIO4, GPIO5, GPIO6."""
        assert expand_range("GPIO[0,2,4:6]") == ["GPIO0", "GPIO2", "GPIO4", "GPIO5", "GPIO6"]

    def test_expand_prefix_range_mixed(self):
        """GPIO[0:2,5,7:9] → GPIO0, GPIO1, GPIO2, GPIO5, GPIO7, GPIO8, GPIO9."""
        assert expand_range("GPIO[0:2,5,7:9]") == [
            "GPIO0",
            "GPIO1",
            "GPIO2",
            "GPIO5",
            "GPIO7",
            "GPIO8",
            "GPIO9",
        ]

    def test_expand_prefix_with_underscore(self):
        """ai_channel[0:3] → ai_channel0, ..."""
        assert expand_range("ai_channel[0:3]") == [
            "ai_channel0",
            "ai_channel1",
            "ai_channel2",
            "ai_channel3",
        ]

    def test_expand_prefix_lowercase(self):
        """ai[0:2] → ai0, ai1, ai2."""
        assert expand_range("ai[0:2]") == ["ai0", "ai1", "ai2"]

    # === Numeric ranges ===

    def test_expand_simple_numeric_range(self):
        """1:4 → 1, 2, 3, 4 (inclusive)."""
        assert expand_range("1:4") == ["1", "2", "3", "4"]

    def test_expand_numeric_range_zero_start(self):
        """0:3 → 0, 1, 2, 3."""
        assert expand_range("0:3") == ["0", "1", "2", "3"]

    def test_expand_numeric_mixed(self):
        """1,3:5,8 → 1, 3, 4, 5, 8."""
        assert expand_range("1,3:5,8") == ["1", "3", "4", "5", "8"]

    # === Pass-through cases ===

    def test_expand_single_string(self):
        """Single string without range pattern returns as-is."""
        assert expand_range("TP_VOUT") == ["TP_VOUT"]

    def test_expand_single_item_brackets(self):
        """GPIO[5] → GPIO5."""
        assert expand_range("GPIO[5]") == ["GPIO[5]"]

    def test_expand_reverse_range(self):
        """7:4 → 7, 6, 5, 4 (reverse)."""
        # Note: this may or may not be supported depending on implementation
        result = expand_range("7:4")
        assert result == ["7", "6", "5", "4"]


def _characteristic(pins):
    return PartCharacteristic(
        function=MeasurementFunction.DC_VOLTAGE,
        direction=Direction.OUTPUT,
        unit="V",
        pins=pins,
    )


def _capability(channels):
    return InstrumentCapability(
        function=MeasurementFunction.DC_VOLTAGE, direction=Direction.INPUT, channels=channels
    )


@pytest.mark.parametrize("written", ["TP1", ["TP1", "TP2"]])
def test_one_name_or_a_list_is_accepted(written):
    names = [written] if isinstance(written, str) else written
    assert _characteristic(written).resolved_pins == names
    assert _capability(written).resolved_channels == names


@pytest.mark.parametrize(
    ("written", "listed"),
    [
        ("CH[1:4]", '["CH1", "CH2", "CH3", "CH4"]'),
        ("1:4", '["1", "2", "3", "4"]'),
        ("GPIO[0,2,4:6]", '["GPIO0", "GPIO2", "GPIO4", "GPIO5", "GPIO6"]'),
        ("CH1, CH2", '["CH1", "CH2"]'),
        ("Dev1/ai[0:3]", '["Dev1/ai0", "Dev1/ai1", "Dev1/ai2", "Dev1/ai3"]'),
        ("J1[1], J1[2]", '["J1[1]", "J1[2]"]'),
        (["TP1", "G[0:1]"], '["TP1", "G0", "G1"]'),
        ("CH[1:100000]", '["CH1", "CH2", ..., "CH100000"]'),
        ("1:100000", '["1", "2", ..., "100000"]'),
        ("1:1000000000000000000000", '["1", "2", ..., "1000000000000000000000"]'),
        ("CH[1,5:100000,7]", '["CH1", "CH5", ..., "CH7"]'),
        (["TP1", "G[0:100000]"], '["TP1", "G0", ..., "G100000"]'),
    ],
)
@pytest.mark.parametrize(("key", "build"), [("pins", _characteristic), ("channels", _capability)])
def test_a_range_is_refused_with_the_list_to_write(key, build, written, listed):
    with pytest.raises(ValidationError, match=re.escape(f"{key}: {listed}")):
        build(written)


@pytest.mark.parametrize(
    "name",
    [
        "D[0]",
        "DATA[12]",
        "J1[1]",
        "GPIO[5]",
        "Dev1/ai0",
        "Dev1/ai[0]",
        "PXI1Slot2/port0/line0",
        "PXI1Slot2:ai0",
        "(@101,102)",
        "(@101:104)",
    ],
)
@pytest.mark.parametrize(
    ("build", "names"),
    [
        (_characteristic, "resolved_pins"),
        (_capability, "resolved_channels"),
    ],
)
def test_a_real_name_is_accepted_unchanged(build, names, name):
    assert getattr(build(name), names) == [name]
    assert getattr(build([name]), names) == [name]


@pytest.mark.parametrize("written", [64, [64]])
def test_an_unquoted_range_that_yaml_reads_as_a_number_says_to_write_a_list(written):
    with pytest.raises(ValidationError, match="write a list of names"):
        _capability(written)
