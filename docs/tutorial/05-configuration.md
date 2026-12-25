# Step 5: Test Configuration

**Goal:** Configure limits, vectors, and mocks for your tests.

## Where Test Config Lives

Test configuration (vectors, limits, mocks) can come from two places:

1. **A sequence file** — `sequences/<id>.yaml` lists the tests a run executes and the limits, sweeps, mocks and retries each one uses. It is the form an operator edits.
2. **Inline pytest markers** — `@pytest.mark.parametrize(...)`, `@pytest.mark.testerkit_limits` on the test function. Bare `pytest` runs use them.

A step of a sequence that states `sweeps`, `mocks` or `retry` replaces the test's own marker for it; `limits` and `prompts` merge by name. (A profile adds one more layer on top, for a sequence's steps or a bare `pytest` run; see [profiles](../how-to/execution/profiles.md).)

## A one-step sequence

Take one test and move its limits, mock and sweep into YAML. The project from step 4 ran bare `pytest`; add `sequences/power.yaml`:

```yaml
# sequences/power.yaml
limits:
  output_voltage: {low: 3.135, high: 3.465, nominal: 3.3, unit: "V"}

steps:
  - name: output_voltage
    test: tests/test_power.py::test_output_voltage
    mocks:
      - {target: dmm.measure_dc_voltage, return_value: 3.31}
    sweeps:
      - {vin: [4.5, 5.0, 5.5], load_current: [0.1, 0.4, 0.8]}
```

The test carries no TesterKit markers. A sweep key is an argument of the test:

```python
# tests/test_power.py
def test_output_voltage(psu, dmm, verify, vin: float, load_current: float):
    psu.set_voltage(vin)
    psu.enable_output()
    verify("output_voltage", dmm.measure_dc_voltage())
```

Make it the project's default sequence in `testerkit.yaml`:

```yaml
# testerkit.yaml (under default_sequence:)
default_sequence: power
```

Then bare `pytest` runs it, one vector per `vin` / `load_current` pair:

```bash
pytest -v --uut-serial=TEST001
pytest --sequence power -k output       # the same sequence, narrowed to matching steps
```

`testerkit validate sequences/power.yaml` checks the file and prints the vector preview. See [How-to → Sequences](../how-to/execution/sequences.md) for every step key, and [Concepts → Sequences](../concepts/execution/sequences.md) for how a step's config is layered over the test's own markers. The full schema is in [reference/configuration](../reference/configuration.md).

## Inline Markers

For inline tweaks, markers work directly on the test function:

```python
import pytest


@pytest.mark.parametrize("vin", [4.5, 5.0, 5.5])
@pytest.mark.testerkit_limits(output_voltage={"low": 3.135, "high": 3.465, "unit": "V"})
def test_output_voltage(vin, context, psu, dmm, measure):
    psu.set_voltage(vin)
    psu.enable_output()
    measure("output_voltage", dmm.measure_dc_voltage())
```

The [`@pytest.mark.testerkit_sweeps(...)`](../reference/pytest/markers.md#testerkit_sweeps) marker defines the same sweeps inline:

```python
@pytest.mark.testerkit_sweeps([{"vin": [4.5, 5.0, 5.5], "load": [0.1, 0.4, 0.8]}])
def test_sweep(vin, load, psu, dmm, measure):
    ...
```

## Vector Expansion

Vectors define test conditions. They work identically inline and on a sequence step.

```yaml
# sequences/power.yaml
sweeps:
  - {input_voltage: [4.5, 5.0, 5.5]}
  - {load_percent: [0, 50, 100]}
```

Each entry in the list is its own loop. Stacked entries cross-product (the
top entry is the outermost, slowest loop). To sweep two values together
instead, put both in one entry — they zip:

```yaml
# sequences/power.yaml
sweeps:
  - {input_voltage: [4.5, 5.0, 5.5], load_percent: [0, 50, 100]}
```

```python
def test_voltage_sweep(dmm, measure, input_voltage, load_percent):
    measure("output_voltage", dmm.measure_voltage())
```

Every sweep key is an argument of the test, or the test takes the `vectors` fixture and loops itself (see [Test vectors and sweeps](../how-to/execution/vector-expansion.md)).

## Accessing Vector Parameters via Context

```python
def test_sweep(context, psu, dmm, measure, input_voltage, load_percent):
    # Get a parameter (returns None if not set)
    vin = context.get_param("input_voltage")

    # Get a parameter with a fallback default
    load = context.get_param("load_percent", 0)

    # Get all parameters
    print(context.params)  # {"input_voltage": 5.0, "load_percent": 50}

    psu.set_voltage(vin)
    measure("output_voltage", dmm.measure_voltage())
```

The context provides:
- `context.get_param("key")` - The value, or `None` if it isn't set
- `context.get_param("key", default)` - The value, or `default` if it isn't set
- `context.params` - All parameters as a dict

## Range Expanders

Instead of listing every value, use a range-expander to generate the list:

```yaml
# sequences/power.yaml
sweeps:
  - {voltage: {linear: {start: 3.0, stop: 5.0, count: 5}}}     # 5 evenly-spaced values
  - {frequency: {logarithmic: {start: 10, stop: 1000000, count: 6}}}     # 6 values 10^1 to 10^6
  - {soak_count: {repeat: {value: 5.0, count: 100}}}      # 100 copies of 5.0
  - {pin: {linear: {start: 1, stop: 16, step: 1}}}      # 1..16
```

Available expanders: `linear` (with `step` or `count`), `logarithmic` and `repeat`, each with named arguments. They work in a sequence step's `sweeps:`; see [Generators](../how-to/execution/sequences.md#generators). In code, import the functions of the same names from `testerkit`; they return lists, so they work in `testerkit_sweeps`: `{"voltage": linear(start=3.0, stop=5.0, count=5)}`.

## Part with Change Detection

Put slow-changing parameters first, and skip slow setup when it is not needed. Ask the instrument whenever it can answer:

```yaml
# sequences/power.yaml
sweeps:
  - {temperature: [25, 85]}      # Outer (changes slowly)
  - {load: [0.1, 0.5]}           # Inner (changes fast)
```

```python
import time


def test_temp_sweep(context, chamber, dmm, measure, temperature, load):
    if abs(chamber.read_temperature() - temperature) > 1.0:
        # Only reconfigure when the chamber is not there yet
        chamber.set_temp(temperature)
        time.sleep(60)  # Wait for stabilization

    measure("output_voltage", dmm.measure_voltage())
```

For a setting that cannot be read back, use `context.changed(key)` instead: `if context.changed("temperature"):`. It is True on the first call and when the value differs from the last one the test asked about. A vector that breaks (an error or a failed `assert`, not a missed limit) right after the change forgets it, so the setup runs again.

## Retries

A measurement can occasionally fail for a genuinely transient reason — a slow-settling rail, an intermittent comms link. The `testerkit_retry` marker runs the test again when it fails or raises an error, and records every attempt:

```python
import pytest


@pytest.mark.testerkit_retry(max_retries=2, delay=0.5)
def test_voltage(dmm, verify):
    verify("voltage", dmm.measure_voltage(), limit={"low": 3.2, "high": 3.4, "unit": "V"})
```

The reading is checked with `verify`: `measure` does not judge its value, so a bad reading there never starts a retry.

`max_retries=2` allows up to two retries (three runs total); `delay` is the wait between them. On a sequence step, the same config goes under the step as a `retry:` block:

```yaml
# sequences/power.yaml
steps:
  - name: voltage
    test: tests/test_power.py::test_voltage
    retry: {max_retries: 2, delay: 0.5}
```

Retries are for transient hardware conditions — not for masking a test that fails because something is genuinely wrong. (Under the hood, `testerkit_retry` drives `pytest-rerunfailures`, a TesterKit dependency.)

## What You Learned

- Config lives in inline markers or a sequence file (`sequences/<id>.yaml`, selected with `default_sequence` or `--sequence`)
- A sequence step that states `sweeps`, `mocks` or `retry` replaces the test's own marker for it (`limits` and `prompts` merge by name)
- Vector expansion: cross-product across keys, keys in one sweep layer zip
- Range expanders (`linear`, `logarithmic`, `repeat`) for compact sweeps
- Accessing vector parameters via `context.get_param()` and `context.params`
- Using `context.changed()` for outer-loop detection
- Retries via the `testerkit_retry` marker

## Continue

Where do these limit values come from? Let's link them to part specifications.

← [Step 4: Add Limits](04-limits.md)  |  [Step 6: Part Specifications →](06-specifications.md)
