# Step 6: Part Specifications

**Goal:** Define part specifications and link test limits to them.

## What You'll Build

A part specification that documents your device and provides traceability for test limits.

## Project Structure

```text
my_project/
├── parts/
│   └── power_board.yaml         # Part specification
├── tests/
│   ├── test_power.py            # Test code (pytest functions or classes)
├── sequences/
│   └── power.yaml               # Sequence — limits, sweeps, mocks per step
└── pyproject.toml
```

## The Part Spec

Define what you're testing:

```yaml
# parts/power_board.yaml
name: "5V to 3.3V Converter"
revision: "A"
description: "Low-dropout regulator module"

pins:
  VIN:
    designator: "J1.1"
    net: "VIN_5V"
    type: power
  VOUT:
    designator: "J1.3"
    net: "VOUT_3V3"
    type: signal
  GND:
    designator: "J1.2"
    net: "GND"
    type: ground

characteristics:
  input_voltage:
    direction: input
    function: dc_voltage
    unit: V
    pins: [VIN]
    bands:
      - value: 5.0
        accuracy: {pct_reading: 10}

  output_voltage:
    direction: output
    function: dc_voltage
    unit: V
    pins: [VOUT]
    bands:
      - value: 3.3
        accuracy: {pct_reading: 5}
```

The file name, `power_board`, is the part's id and, because the file sets no `part_number:`, its part number too. Check that the file loads:

```text
$ testerkit part list
example_part
power_board
```

`testerkit part show power_board` prints the part as TesterKit reads it. A file with a mistake is listed with the problem instead of being skipped.

## Choosing the Part

A run uses one part. A project made by `testerkit init --tier bench` already holds `parts/example_part.yaml`, so with `power_board.yaml` beside it a run has two parts to choose from and stops:

```text
ERROR: part: 2 part definitions found (example_part, power_board) and nothing selects one
  Fix: pass --uut-part-number <number> (and --uut-revision <rev>)
```

Pass the part number, or delete `example_part.yaml` and the only part is used automatically:

```text
$ pytest --uut-part-number power_board
station:  starter   (the only station definition)
part:  power_board   (--uut-part-number)
```

## What the Spec Defines

### Part Identity

```yaml
# parts/power_board.yaml
name: "5V to 3.3V Converter"
revision: "A"
description: "..."
```

### Pins

Physical connection points on the device. The key (`VIN`) is the pin's name:

```yaml
# parts/power_board.yaml
pins:
  VIN:
    designator: "J1.1"     # Physical marking
    net: "VIN_5V"          # Schematic net name
    type: power            # signal (default), ground, power, reference
```

### [Characteristics](../concepts/configuration/capabilities.md)

Measurable properties with expected values (each entry in `bands:` is a [`SpecBand`](../reference/data/models.md) — an expected value with the operating conditions it applies at):

```yaml
# parts/power_board.yaml
characteristics:
  output_voltage:
    direction: output      # UUT outputs this
    function: dc_voltage   # DC voltage measurement
    unit: V
    pins: [VOUT]           # Measured at this pin
    bands:
      - value: 3.3         # Expected value
        accuracy:
          pct_reading: 5   # ±5% tolerance
```

## Deriving Limits from Specs

A limit in a [sequence](../how-to/execution/sequences.md) can pull its bounds straight from the part spec. Set `characteristic:` on the limit and TesterKit reads that characteristic's value and accuracy from the part spec — at the operating condition in play — and turns it into `low`/`high`:

```yaml
# sequences/power.yaml
limits:
  output_voltage:
    characteristic: output_voltage    # pull value + accuracy from the part spec

steps:
  - name: output_voltage
    test: tests/test_power.py::test_output_voltage
```

With the spec above (`3.3 V ± 5%`) that resolves to `low: 3.135`, `high: 3.465` automatically. Change the spec and every test that references it follows — no hand-computed numbers to keep in sync.

When a limit doesn't come from a part spec, write explicit `low`/`high` instead:

```yaml
# sequences/power.yaml
limits:
  output_voltage:
    low: 3.135
    high: 3.465
    nominal: 3.3
    unit: V
    spec_ref: "TPS54302 datasheet, Table 6.5"   # free-text note, documentation only
```

`spec_ref` is a free-text [traceability](../how-to/execution/traceability.md) note recorded with the measurement — it isn't read to compute the limit. The field that links a limit to the spec is `characteristic:`.

## Guardbanding

For production testing, you often want tighter limits than the spec allows. This is called guardbanding:

```text
Spec:       3.3V ± 5%  = 3.135V to 3.465V
Guardband:  10% tighter
Production: 3.1515V to 3.4485V
```

Guardband lives on the limit. Add `guardband_pct:` to a limit and the resolved window tightens by that percentage (half of it off each end of a two-sided window):

```yaml
# sequences/power.yaml (under limits:)
limits:
  output_voltage:
    characteristic: output_voltage    # spec band 3.135 .. 3.465
    guardband_pct: 10                 # production window 3.1515 .. 3.4485
```

`guardband_pct:` also tightens a limit written with `low` / `high` and one set with `tolerance_pct:`. There is no run-wide guardband option; to give a profile a different margin, override that limit in the profile. (To set a band width directly from a nominal instead of the spec's accuracy, use `tolerance_pct:`.)

## Conditions

Characteristics can have different values at different operating conditions:

```yaml
# parts/power_board.yaml
characteristics:
  output_voltage:
    direction: output
    function: dc_voltage
    unit: V
    pins: [VOUT]
    bands:
      - value: 3.3
        accuracy: {pct_reading: 5}
        when:
          temperature: 25    # At room temperature
          load: 0.5

      - value: 3.3
        accuracy: {pct_reading: 7}   # Wider tolerance at high temp
        when:
          temperature: 85
          load: 0.5
```

A `when:` value is a single value (as above), a list of values, or a bound `{low, high, comparator, unit}` such as `temperature: {low: 0, high: 50, comparator: GELT, unit: degC}`. The names (`temperature`, `load`) are shipped dimensions; a name of your own works as written, and one that is close to a shipped name loads with a warning that names it. Sweep values for a known dimension are read in its standard unit. Bands may overlap only when one lies wholly inside the other, and the innermost band wins; see [Parts](../concepts/configuration/parts.md#specifications-with-conditions).

Sweep these conditions from the step and bind the limit to the characteristic — TesterKit picks the `SpecBand` whose `when:` matches each vector:

```yaml
# sequences/power.yaml
limits:
  output_voltage:
    characteristic: output_voltage    # ±5% at 25 °C, ±7% at 85 °C — picked per vector

steps:
  - name: output_voltage
    test: tests/test_power.py::test_output_voltage
    sweeps:
      - temperature: [25, 85]
      - load: [0.5]
```

A vector no band covers is an error, never a missing limit. Sweeping `temperature: [25, 60]` against the two bands above, the 25 °C vector passes and the 60 °C vector stops with:

```text
ConfigError: characteristics.output_voltage.bands: characteristic 'output_voltage' of part 'power_board' has no spec band at temperature=60, load=0.5; its bands apply when: {temperature: 25, load: 0.5}, {temperature: 85, load: 0.5}
  Fix: add a band whose `when:` covers these values to the part, or make the test supply them as params
```

Each sweep key becomes a test argument, so the test takes them:

```python
def test_output_voltage(dmm, verify, temperature, load):
    verify("output_voltage", dmm.measure_dc_voltage())
```

## Why Separate Spec from Sequence?

| Spec (parts/*.yaml) | Sequence (sequences/*.yaml) |
|-------|--------|
| What the part SHOULD do | Which tests run and how they exercise it |
| From datasheet/requirements | Test-specific parameters |
| Rarely changes | May change per environment |
| Shared across sequences | One sequence per test flow |

## Complete Example

**parts/power_board.yaml:**
```yaml
# parts/power_board.yaml
name: "5V to 3.3V Converter"

pins:
  VIN:
    designator: "J1.1"
    type: power
  VOUT:
    designator: "J1.3"
    type: signal

characteristics:
  input_voltage:
    direction: input
    function: dc_voltage
    unit: V
    pins: [VIN]
    bands:
      - value: 5.0
        accuracy: {pct_reading: 10}

  output_voltage:
    direction: output
    function: dc_voltage
    unit: V
    pins: [VOUT]
    bands:
      - value: 3.3
        accuracy: {pct_reading: 5}
```

**sequences/power.yaml:**
```yaml
# sequences/power.yaml
limits:
  output_voltage:
    characteristic: output_voltage

steps:
  - name: output_voltage
    test: tests/test_power.py::test_output_voltage
    mocks:
      - target: dmm.measure_dc_voltage
        return_value: 3.31
```

**tests/test_power.py:**
```python
def test_output_voltage(dmm, verify):
    """Verify output voltage meets the spec-derived limit."""
    verify("output_voltage", dmm.measure_dc_voltage())
```

## Traceability Chain

```text
Datasheet → Spec → Test Requirement → Sequence Limits → Test Code → Measurement
     ↓          ↓           ↓                ↓             ↓           ↓
  3.3V±5%   conditions   limit          low/high      verify     3.31V PASS
```

Every measurement can be traced back to the original specification.

## What You Learned

- Part specification structure (name, revision, pins, characteristics)
- Auto-deriving limits from the spec with `characteristic:`
- Conditions for operating points
- Guardbanding a limit with `guardband_pct:`
- Traceability from spec to test results

## Continue

Now let's connect to real instruments.

← [Step 5: Test Configuration](05-configuration.md)  |  [Step 7: Real Instruments →](07-real-instruments.md)
