"""The shared-meter note reaches the station's report, and example 06 takes its meter (#162)."""

from __future__ import annotations

from pathlib import Path

import pytest

from testerkit.matching.service import station_match_report
from testerkit.store import get_part, get_station

_EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "06-station-instruments"


def test_example_06_reads_the_rail_with_the_multimeter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(_EXAMPLE)
    part, station = get_part("buck_3v3"), get_station("bench_01")
    assert part is not None and station is not None

    report = station_match_report(part, station)

    served = {m.characteristic: m.matched_by for m in report.matches}
    assert report.compatible
    rail = served["rail_3v3"]
    assert rail is not None and rail.role == "dmm" and not rail.readback
    assert report.notes == []


@pytest.mark.parametrize(
    ("switch", "how"),
    [
        ("", "; the station has no switch, so someone has to move the probe during the test"),
        ("  scanner: {type: switch, mock: true}\n", " through a switch; the station has scanner"),
    ],
)
def test_a_station_s_switch_is_known_by_its_type(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, switch: str, how: str
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "parts").mkdir()
    (tmp_path / "stations").mkdir()
    (tmp_path / "instruments").mkdir()
    (tmp_path / "instruments" / "meter.yaml").write_text(
        "manufacturer: Acme\nmodel: M1\ntype: dmm\ncapabilities:\n"
        "  - {function: dc_voltage, direction: input,\n"
        "     signals: {voltage: {range: {low: 0, high: 10, unit: V}}}}\n"
    )
    rail = "{function: dc_voltage, direction: output, unit: V, pin: V, bands: [{nominal: 3}]}"
    (tmp_path / "parts" / "p.yaml").write_text(
        f"pins: {{V: {{designator: J1}}, W: {{designator: J2}}}}\ncharacteristics:\n"
        f"  rail_3v3: {rail}\n  rail_5v: {rail.replace('pin: V', 'pin: W')}\n"
    )
    (tmp_path / "stations" / "s.yaml").write_text(
        "instruments:\n  dmm: {definition: meter, mock: true}\n" + switch
    )
    part, station = get_part("p"), get_station("s")
    assert part is not None and station is not None

    assert station_match_report(part, station).notes == ["dmm serves rail_3v3 and rail_5v" + how]
