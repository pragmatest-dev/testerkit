"""Tests for SpecBand YAML parsing in catalog loader."""

from pathlib import Path

from testerkit.models.capability import RangeSpec, Signal
from testerkit.store import load_catalog_entry


def _range(cond: object) -> RangeSpec:
    """Narrow a union-typed ``when``-clause entry to RangeSpec for assertions."""
    assert isinstance(cond, RangeSpec), f"expected RangeSpec, got {type(cond).__name__}"
    return cond


def test_parse_parameter_with_specs():
    """SpecBand list parsed from YAML dict."""
    data = {
        "range": {"low": 0.1, "high": 750, "unit": "V"},
        "accuracy": {"pct_reading": 0.07, "pct_range": 0.02},
        "bands": [
            {
                "when": {"frequency": {"low": 3, "high": 5, "unit": "Hz"}},
                "accuracy": {"pct_reading": 0.35, "pct_range": 0.03},
            },
            {
                "when": {"frequency": {"low": 5, "high": 300, "unit": "Hz"}},
                "accuracy": {"pct_reading": 0.07, "pct_range": 0.02},
            },
        ],
    }
    param = Signal(**data)
    assert param.bands is not None
    assert len(param.bands) == 2

    spec0 = param.bands[0]
    assert spec0.accuracy is not None
    assert _range(spec0.when["frequency"]).low == 3
    assert spec0.accuracy.pct_reading == 0.35

    spec1 = param.bands[1]
    assert _range(spec1.when["frequency"]).high == 300


def test_parse_parameter_without_specs():
    """Backward compat: no specs field → specs=None."""
    data = {
        "range": {"low": 0, "high": 100, "unit": "V"},
        "accuracy": {"pct_reading": 0.01},
    }
    param = Signal(**data)
    assert param.bands is None


def test_parse_34461a_ac_voltage_bands():
    """Real catalog entry round-trip: 34461A ac_voltage has frequency bands."""
    catalog_dir = Path(__file__).resolve().parents[2] / "instruments"
    path = catalog_dir / "keysight_34461a.yaml"
    if not path.exists():
        return  # Skip if catalog not present

    entry = load_catalog_entry(path, catalog_dir=catalog_dir)

    # Find ac_voltage capability
    ac_cap = None
    for cap in entry.capabilities:
        if cap.function.value == "ac_voltage":
            ac_cap = cap
            break

    assert ac_cap is not None, "ac_voltage capability not found"
    voltage_param = ac_cap.signals.get("voltage")
    assert voltage_param is not None
    assert voltage_param.bands is not None
    assert len(voltage_param.bands) == 4

    # First band: 3-5 Hz, worst accuracy
    band0 = voltage_param.bands[0]
    assert band0.accuracy is not None
    band0_freq = _range(band0.when["frequency"])
    assert band0_freq.low == 3
    assert band0_freq.high == 5
    assert band0.accuracy.pct_reading == 0.35

    # Frequency should be in conditions dict
    freq_cond = ac_cap.conditions.get("frequency")
    assert freq_cond is not None
