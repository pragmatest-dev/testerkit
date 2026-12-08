# Parts

A **Part** is what you're testing — a PCB, module, or device. Part specs define the physical interface and electrical characteristics that need to be tested.

## Part Specification

Part specs are defined in YAML files, in `parts/<name>.yaml`; a file may sit in a subfolder of `parts/`, and a file whose name starts with `_` is not a part. The file name is the part's id; an `id:` key inside the file is an error. `name:` is optional and defaults to the id. Two files in `parts/` with one file name are an error when `pytest` starts, and `testerkit part list` shows both with the problem.

```yaml
# parts/power_board.yaml
name: "5V to 3.3V Converter"
part_number: "DPB-001"
revision: "A"

pins:
  VIN:
    designator: "J1.1"
    net: "VIN_5V"
    type: power
  VOUT:
    designator: "J1.3"
    net: "VOUT_3V3"
    type: signal
characteristics:
  input_voltage:
    direction: input       # UUT receives this
    function: dc_voltage
    unit: V
    pins: [VIN]
    bands:
      - value: 5.0
        accuracy:
          pct_reading: 10  # ±10% tolerance

  output_voltage:
    direction: output      # UUT provides this
    function: dc_voltage
    unit: V
    pins: [VOUT]
    bands:
      - value: 3.3
        accuracy:
          pct_reading: 5   # ±5% tolerance
```

List the parts in a project with `testerkit part list`, and print one with its `base:` resolved with `testerkit part show <name>`. `show` prints the part in authoring syntax, as you would write the file: defaults, empty fields and computed fields are left out, and a band row with rows nested inside it carries a `# minus bands[N]` note. The output leaves out `base:` and starts with a comment naming each file it merged, for example `# variant (parts/variant.yaml), built on base_board (parts/base_board.yaml)`. A second comment line names the folder those paths are relative to: the project folder, or the current folder when no `testerkit.yaml` is found:

```text
$ testerkit part list
example_part
power_board
power_board_industrial
```

A file that fails to load is listed as `<name>  (problem: <file>: <field>: <what is wrong>)` and the command still exits 0.

## Pins

**Pins** represent physical connection points on the UUT — connectors, test points, or pads. The key (`VIN`, `VOUT`) is the pin's name; `designator` is the label on the board.

```yaml
# parts/power_board.yaml
pins:
  VIN:
    designator: "J1.1"     # Physical designator
    net: "VIN_5V"          # Schematic net name
    type: power
  VOUT:
    designator: "J1.3"
    net: "VOUT_3V3"
    type: signal
  SDA:
    designator: "J2.1"
    net: "I2C_SDA"
    type: signal
```

`designator` is required; `net`, `type` and `description` are optional.

### Pin Types

| Type | Description |
|------|-------------|
| `signal` | General measured/stimulated signal (default) |
| `ground` | Current return / reference |
| `power` | Power input/output (VIN, VOUT) |
| `reference` | Voltage reference, not driven |

## Characteristics

**Characteristics** are measurable properties of the part. The key of each entry is its name; do not repeat it as `name:` (that is an error). Each one is written with these keys:

- **`direction`** — does the UUT provide or receive this? (`input` / `output` / `bidir`)
- **`function`** — the measurement function (`dc_voltage`, `ac_voltage`, …); see [MeasurementFunction](../../reference/configuration.md)
- **`unit`** — the engineering unit (`V`, `mV`, `A`, …); checked against the [shipped units](../../reference/configuration.md#names-and-units) and the project's own `units:` at load
- **`pin`** or **`pins`** — which pin(s) the measurement is taken on (`pins` takes a list; `net` or `signal_group` also work)
- **`bands`** — expected values and tolerances, per operating point

### Direction Matters

The `direction` field describes the UUT's perspective:

| Direction | Meaning | Instrument Needs |
|-----------|---------|------------------|
| `input` | UUT receives power/signal | Instrument must **source** |
| `output` | UUT provides power/signal | Instrument must **measure** |
| `bidir` | UUT both receives and provides | Instrument must do both |

### Multiple Characteristics Per Pin

A single pin can have multiple characteristics:

```yaml
# parts/power_board.yaml
pins:
  VOUT:
    designator: "J1.3"
    type: signal
characteristics:
  output_voltage:
    pins: [VOUT]
    direction: output
    function: dc_voltage
    unit: V
    bands:
      - value: 3.3
        accuracy:
          pct_reading: 5

  output_ripple:
    pins: [VOUT]           # Same pin, different measurement
    direction: output
    function: ac_voltage
    unit: mV
    bands:
      - value: 0
        accuracy:
          absolute: 50
```

## Specifications with Conditions

Each characteristic has one or more **spec bands** (the entries under `bands:`) that define expected values at specific operating conditions. A band's `when:` names conditions (`temperature`, `load`, `input_voltage`, …) and gives each one a bound `{low, high, comparator, unit}`, a single value, or a list of values:

```yaml
# parts/power_board.yaml
characteristics:
  output_voltage:
    direction: output
    function: dc_voltage
    unit: V
    pins: [VOUT]
    bands:
      - when:
          temperature: {low: 0, high: 50, comparator: GELT, unit: degC}
        value: 3.3
        accuracy:
          pct_reading: 5     # ±5% tolerance

      - when:
          temperature: {low: 50, high: 85, unit: degC}
        value: 3.3
        accuracy:
          pct_reading: 7     # Wider tolerance at high temp
```

`comparator` says which ends of the bound are included. The default `GELE` includes both ends, so the first band above uses `GELT` (low end in, high end out) to leave 50 °C to the second band. The other two-sided comparators are `GTLE` (low end out, high end in) and `GTLT` (both out); a one-sided comparator (`LT`, `LE`, `GT`, `GE`) takes only its own bound.

How bands are read:

- **Order does not matter.** When a value falls in more than one band, the innermost band — the one that lies wholly inside the others — is used.
- **Bands that overlap must be nested.** Two bands that partly overlap, or describe the same region, are an error when the part loads:

  ```yaml
  # parts/overlap.yaml (invalid)
  pins:
    VOUT: {designator: "J1.3"}
  characteristics:
    output_voltage:
      function: dc_voltage
      direction: output
      unit: V
      pins: [VOUT]
      bands:
        - when: {temperature: {low: 0, high: 50, unit: degC}}
          value: 3.3
          accuracy: {pct_reading: 5}
        - when: {temperature: {low: 40, high: 85, unit: degC}}
          value: 3.3
          accuracy: {pct_reading: 7}
  ```

  ```text
  parts/overlap.yaml: characteristics.output_voltage.bands[1]: bands[0] and bands[1] overlap at temperature between 40 and 50, and neither lies inside the other
    Fix: make one row's conditions fall wholly inside the other's, or change an edge so the rows do not overlap
  ```
- **A `when:` name is any name, matched exactly.** The band applies when the test has a sweep or param of the same name (`temperature` matches `temperature`, not `temp` or `Temperature`). TesterKit ships no list of condition names and accepts no synonyms.
- **`dimensions:` in `testerkit.yaml` is optional.** It lists the condition names the project uses, each with an optional `description:`. Once it lists names, a `when:` name close to a listed one (`tempurature` for `temperature`) loads with a warning that names the listed spelling; a project that lists none is never warned. See [Names and units](../../reference/configuration.md#names-and-units).

  ```yaml
  # testerkit.yaml (under dimensions:)
  dimensions:
    temperature:
      description: Ambient temperature at the UUT
    load_current:
  ```
- **Units convert within one quantity.** A bound written with a `unit:` is read in the standard unit of its quantity (`mV` as `V`, `kHz` as `Hz`), and a swept value is a plain number in that standard unit. Bounds of one name written in `mV` and `V` compare; bounds written in units of two quantities (`V` and `A`) are an error when the part loads.
- **A gap is an error at run time.** A value that falls in no band errors the step with the bands' `when:` listed; the step never runs with no limit. A limit that states its own `low` / `high` does not consult the part's bands.

### Accuracy Options

| Field | Description |
|-------|-------------|
| `pct_reading` | Percentage of the measured value |
| `pct_range` | Percentage of the full range |
| `absolute` | Fixed absolute tolerance value |

Multiple accuracy components can be combined (e.g., `pct_reading: 1.0, absolute: 0.01` means ±(1% of reading + 0.01)).

On a part characteristic, the tolerance window is computed around the band `value`, and `pct_range` is taken against that same value, so it behaves like `pct_reading` there: `pct_range: 5` on a `value: 3.3` band gives ±0.165 V. Capability matching compares `pct_range` separately, against the instrument's [catalog](../../reference/instruments/schema.md) accuracy.

A limit that takes its bounds from a characteristic with a one-sided comparator keeps one edge of that tolerance window: the top edge for `LE` / `LT`, the bottom edge for `GE` / `GT`. With `value: 3.3` and `pct_reading: 5`, `LE` gives `high: 3.465` and `GE` gives `low: 3.135`. See [one-sided limits](../../how-to/execution/limits.md#one-sided-limits).

## Signal Groups (Buses)

Group related signals for protocols like I2C, SPI, or UART:

```yaml
# parts/power_board.yaml
pins:
  SDA:
    designator: "J2.1"
    type: signal
  SCL:
    designator: "J2.2"
    type: signal
signal_groups:
  i2c_main:
    protocol: i2c
    signals:
      - pin: SDA
        role: data
      - pin: SCL
        role: clock
    parameters:
      frequency: 400000
```

`role:` inside a signal group's `signals:` names the signal's job on the bus (`data`, `clock`, `chip_select`, …); that key stays.

## Minimal Spec

The simplest spec that works:

```yaml
# parts/power_board.yaml
name: "Minimal Example"

pins:
  VOUT:
    designator: "J1.1"

characteristics:
  output_voltage:
    direction: output
    function: dc_voltage
    unit: V
    pins: [VOUT]
    bands:
      - value: 5.0
        accuracy:
          pct_reading: 10
```

## Part Numbers

The `part_number` field is the manufacturing part number — the one printed or scanned on the unit. When a file does not set it, the part number is the file name. Every test result records it as `uut_part_number`, the operator-facing identifier (distinct from the part's file-name id, which results record as `part_definition`). Then filter yield by part number. See [traceability](../../how-to/execution/traceability.md).

```yaml
# parts/power_board.yaml
part_number: "DPB-001"
name: "5V to 3.3V Converter"
```

## Choosing the Part

A run uses one part, chosen once at session start, and the header says which and why:

```text
station:  starter   (the only station definition)
part:  example_part   (the only part definition)
```

The order is:

1. `--uut-part-number <number>` (with `--uut-revision <rev>` when part files differ by revision) selects the file whose `part_number` matches. The number matches without regard to case. A file that sets `revision:` serves only that revision; a file without one serves every revision. When both a file stating the revision and a file serving every revision match, the file stating it wins.
2. Otherwise the project's only part file. With `--uut-revision` and no number, that file must not state a different revision.
3. Several part files and no flag is an error that lists the part numbers:

   ```text
   ERROR: part: 3 part definitions found (DPB-001, DPB-001-IND, example_part) and nothing selects one
     Fix: pass --uut-part-number <number> (and --uut-revision <rev>)
   ```

A number no file claims is also an error, listing the numbers found. A number whose files state several revisions, with no `--uut-revision`, is an error that lists them and names `--uut-revision` as the fix; a revision none of them serves is an error that names the part number and the revisions found. Two files claiming one part number and revision is an error naming both.

## Variant Inheritance

Part families can share specs using the `base` field. A variant inherits everything from its base part and overrides what it states:

```yaml
# parts/power_board_industrial.yaml
base: power_board              # Inherits from parts/power_board.yaml
part_number: "DPB-001-IND"
name: "5V to 3.3V Converter (Industrial)"

# Entries merge by name: output_voltage replaces the base's entry whole,
# input_voltage and the pins are inherited.
characteristics:
  output_voltage:
    direction: output
    function: dc_voltage
    unit: V
    pins: [VOUT]
    bands:
      - value: 3.3
        accuracy:
          pct_reading: 3          # Tighter tolerance for industrial
```

Inheritance rules:
- **Header fields** (`name`, `description`, `revision`, `part_number`, `datasheet`, `schematic`, `driver`) — inherited when absent in the variant. A variant that inherits its base's `part_number` is chosen with `--uut-part-number` and `--uut-revision`, so give it its own `revision:` (or its own `part_number`).
- **Entries** (`pins`, `characteristics`, `signal_groups`) — merge by name: an entry the variant names replaces the inherited entry whole, a new name is added, and `name: null` removes an inherited entry.
- Any other key the variant states replaces the base's whole, and `key: null` clears an inherited key.
- The id (the variant's file name) always comes from the variant.
- A `base:` chain that loops back is an error naming the chain.

## Loading Parts

In Python:

```python
from pathlib import Path

from testerkit.store import load_part

part = load_part(Path("parts/power_board.yaml"))
print(part.id)
# Nominal lives on each SpecBand, not on the characteristic itself.
# Resolve the right band for the current operating point:
char = part.characteristics["output_voltage"]
band = char.get_spec_at({"temperature": 25, "load": 0.5})
if band is not None:
    print(band.value)
```

## Next Steps

- [Stations](stations.md) — Configuring test benches
- [Capabilities](capabilities.md) — Understanding capability matching
- [Configuration Reference](../../reference/configuration.md) — YAML schema details
