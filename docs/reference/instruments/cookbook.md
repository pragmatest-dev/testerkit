# Instrument definition cookbook

Worked recipes for the recurring datasheet shapes you'll meet when authoring an instrument definition in `instruments/`. One recipe per shape, most with the wrong YAML and the right YAML side-by-side. Read the [instrument definition schema reference](schema.md) first for the field definitions and the [decision tree](schema.md#decision-tree--where-does-this-datasheet-spec-go) for where each datasheet spec goes, then come here for the worked YAML.

Blocks that start at `signals:`, `conditions:`, `controls:` or `attributes:` are fragments. The first-line comment of each block says where it sits: `(under capabilities[]:)` is inside one entry of a definition's `capabilities:` list (next to its `function:` and `direction:`), `(under capabilities:)` is a list of capability entries, and `(under attributes:)` is the file root, where the `attributes:` key holds instrument-wide facts. A bare `attributes:` inside a capability block is that capability's own attributes.

Three rules recur through the recipes:

- A [`SpecBand`](schema.md#specband--condition-dependent-overrides) is a spec that applies only at certain operating points. Its `when:` keys must each name a signal, condition or control on the same capability. A key that names nothing still loads, but its band never matches, so check the names in `testerkit instrument show`.
- A signal's top-level `accuracy` (or `value`) is the fallback for any operating point no band covers. Bands override it field by field.
- A band with a `comparator: GELT` range includes its low edge and excludes its high edge. Two bands that share an edge must give it to one of them, or the file fails to load with a "make the shared edge belong to one row" error.

After writing a recipe into a file, run `testerkit instrument list` to confirm the file loads, and `testerkit instrument show NAME` to see the resolved definition. See [Validating a definition](schema.md#validating-a-definition).

## 1. Accuracy by frequency band → SpecBands

Any value that varies by an operating condition becomes SpecBands on the signal. The top-level `accuracy` below is the best-case value, used where no band applies; each band overrides it for its frequency range. The first two bands carry `comparator: GELT` so they own their low edge and give up their high edge; the third band meets the second at 20 kHz, which the second has already given up, so it needs no comparator.

```yaml
# instruments/keysight_34461a.yaml (under capabilities:)
# Datasheet: AC voltage accuracy varies by frequency
#   20-100 Hz: ±0.1% rdg + 0.02% range
#   100-20kHz: ±0.05% rdg + 0.01% range
#   20-100kHz: ±0.2% rdg + 0.05% range
- function: ac_voltage
  direction: input
  channels: [input]
  signals:
    voltage:
      range: {low: 0, high: 750, unit: V}
      accuracy: {pct_reading: 0.05, pct_range: 0.01}  # best-case default
      resolution: {digits: 6.5}
      bands:
        - when:
            frequency: {low: 20, high: 100, comparator: GELT, unit: Hz}
          accuracy: {pct_reading: 0.1, pct_range: 0.02}
        - when:
            frequency: {low: 100, high: 20000, comparator: GELT, unit: Hz}
          accuracy: {pct_reading: 0.05, pct_range: 0.01}
        - when:
            frequency: {low: 20000, high: 100000, unit: Hz}
          accuracy: {pct_reading: 0.2, pct_range: 0.05}
  conditions:
    frequency:
      range: {low: 20, high: 100000, unit: Hz}
```

## 2. Multi-row performance table → SpecBands (not flat attributes)

Any table where a value varies by a condition becomes SpecBands on a signal.

```yaml
# instruments/keysight_34461a.yaml (under capabilities[]:)
# Datasheet: reading rate varies by frequency band and acquisition mode
#   Single, 20-100 Hz: 14 rdgs/s
#   Single, 100-1kHz: 24 rdgs/s
#   Automatic, 400Hz-20kHz: 6.6 rdgs/s
#
# WRONG — flat attributes:
#   reading_rate_single_20hz: {value: 14}
#   reading_rate_auto_400hz: {value: 6.6}
#
# RIGHT — SpecBands on a signal (every when: key names a signal, condition
# or control on this capability; the acquisition_mode control matches by
# option value, not a range):
  signals:
    reading_rate:
      range: {low: 5.5, high: 28}
      bands:
        - when:
            acquisition_mode: single
            fundamental_frequency: {low: 20, high: 100, comparator: GELT, unit: Hz}
          value: 14
        - when:
            acquisition_mode: single
            fundamental_frequency: {low: 100, high: 1000, unit: Hz}
          value: 24
        - when:
            acquisition_mode: automatic
            fundamental_frequency: {low: 400, high: 20000, unit: Hz}
          value: 6.6
  conditions:
    fundamental_frequency:
      range: {low: 20, high: 20000, unit: Hz}
  controls:
    acquisition_mode:
      options: ["single", "automatic"]
```

The same pattern applies to sweep time, settling time, or any table with rows. Rows that give a value at exact points are written as a range with equal `low` and `high`. Gaps between rows are not interpolated: an operating point that no band covers, with no top-level value to fall back on, is [unspecified](../../concepts/configuration/capabilities.md#unspecified-operating-points). A run checks for such gaps only when its phase requires `bands_covered` (see [the schema reference](schema.md) and [Phase requirements](../configuration.md#phase-requirements)); no built-in phase does.

```yaml
# instruments/audio_analyzer.yaml (under capabilities[]:)
# Datasheet: Frequency sweep time varies by number of frequencies
#   5 freqs: 0.2 s, 30 freqs: 1.1 s, 100 freqs: 3.5 s, 200 freqs: 6.9 s
#
# WRONG — flat attributes:
#   sweep_time_5_freq: {value: 0.2, unit: s}
#   sweep_time_30_freq: {value: 1.1, unit: s}
#
# RIGHT — SpecBands:
  signals:
    sweep_time:
      range: {low: 0.2, high: 6.9, unit: s}
      bands:
        - when: {num_frequencies: {low: 5, high: 5}}
          value: 0.2
        - when: {num_frequencies: {low: 30, high: 30}}
          value: 1.1
        - when: {num_frequencies: {low: 100, high: 100}}
          value: 3.5
        - when: {num_frequencies: {low: 200, high: 200}}
          value: 6.9
  controls:
    num_frequencies:
      range: {low: 5, high: 200}
```

## 3. Dual-unit values → two attributes

```yaml
# instruments/audio_analyzer.yaml (under capabilities[]:)
# Datasheet: "Residual distortion: 0.004% or −87 dB"
# These are alternate representations of the same fixed hardware floor,
# specific to the distortion measurement, so they sit on that capability.
# Create BOTH as attributes:
attributes:
  residual_distortion_pct: {value: 0.004, unit: "%"}
  residual_distortion_dB: {value: -87, unit: dB}
```

## 4. Accuracy with unit different from signal

When the datasheet states accuracy in a different unit than the signal, such as distortion in % with accuracy in dB, power in W with accuracy in dBm, or gain in V/V with accuracy in dB, add `unit:` to the `accuracy:` entry. The `unit:` describes the `absolute` term only; `pct_reading` and `pct_range` are always percent of reading and percent of range.

```yaml
# instruments/audio_analyzer.yaml (under capabilities[]:)
# Example: signal range in percent, accuracy specified as ±0.8 dB
signals:
  distortion:
    range: {low: 0, high: 100, unit: "%"}
    accuracy: {absolute: 0.8, unit: dB}
    resolution: {value: 0.0001, unit: "%"}

```

```yaml
# instruments/power_meter.yaml (under capabilities[]:)
# Example: signal in watts, accuracy in dBm
signals:
  power:
    range: {low: 0, high: 10, unit: W}
    accuracy: {absolute: 0.5, unit: dBm}
```

## 5. Accuracy, resolution and range go in their own fields

Accuracy, resolution and range each have their own fields on a signal: `accuracy:` ([`AccuracySpec`](../data/models.md#accuracyspec)), `resolution:` ([`ResolutionSpec`](../data/models.md#resolutionspec)) and `range:` ([`RangeSpec`](../data/models.md#rangespec)). If a datasheet value fits one, put it there. Don't store it as a named [`Attribute`](../data/models.md#attribute).

```yaml
# instruments/keysight_34461a.yaml (under capabilities[]:)
# Datasheet: "Frequency Accuracy: ±0.01% of reading"
# This is an accuracy spec (pct_reading). Don't store it as an attribute.
#
# WRONG — flat attribute on the capability:
attributes:
  frequency_accuracy_pct_reading: {value: 0.01, unit: "%"}
#
# RIGHT — if a frequency signal exists on this capability:
signals:
  frequency:
    accuracy: {pct_reading: 0.01}
```

If the capability has no frequency signal of its own, such as a spec for a counter subsystem that is not a measured signal, keep it as an attribute on the capability. The name must not encode the accuracy type:

```yaml
# instruments/keysight_34461a.yaml (under capabilities[]:)
attributes:
  frequency_accuracy: {value: 0.01, unit: "%"}
```

```yaml
# instruments/keysight_34461a.yaml (under capabilities[]:)
# Datasheet: "Resolution: 6.5 digits"
# This is a resolution spec. Don't store it as an attribute.
#
# WRONG:
attributes:
  resolution_digits: {value: 6.5}
#
# RIGHT:
signals:
  voltage:
    resolution: {digits: 6.5}
```

## 6. Ranges → conditions (not flat attribute pairs)

```yaml
# instruments/audio_analyzer.yaml (under capabilities[]:)
# Datasheet: "Harmonic Frequency Range: 40 Hz–50 kHz"
# This is a range that bounds where the instrument operates.
# Schema decision tree: "Frequency / temperature / humidity envelope"
#   → capabilities[].conditions.X.range
#
# WRONG — flat attributes:
#   harmonic_frequency_min: {value: 40, unit: Hz}
#   harmonic_frequency_max: {value: 50000, unit: Hz}
#
# RIGHT — condition:
conditions:
  harmonic_frequency:
    range: {low: 40, high: 50000, unit: Hz}
```

## 7. Shared controls — follow the datasheet's "applies to"

```yaml
# instruments/keysight_34461a.yaml (under capabilities:)
# A datasheet lists each user-selectable setting against the functions it
# applies to. Put each control only on the listed capabilities. Match what
# the datasheet states; don't add a control the datasheet doesn't list.
#
# Example — settings and the functions they apply to:
#   range → all: dc_voltage, ac_voltage, resistance
#   filter_type → ac_voltage, resistance only
#   averaging_count → dc_voltage only
#
# RIGHT — each control appears only where the datasheet lists it:

- function: dc_voltage
  direction: input
  controls:
    range:
      options: [0.1, 1, 10, 100]
      unit: V
    averaging_count:       # dc_voltage only
      range: {low: 1, high: 100}

- function: ac_voltage
  direction: input
  controls:
    range:
      options: [0.1, 1, 10, 100]
      unit: V
    filter_type:           # ac_voltage and resistance only
      options: ["none", "lowpass", "highpass"]

- function: resistance
  direction: input
  controls:
    range:
      options: [100, 1000, 10000, 100000]
      unit: ohm
    filter_type:           # ac_voltage and resistance only
      options: ["none", "lowpass", "highpass"]

# WRONG — putting filter_type on dc_voltage (datasheet doesn't list it)
# WRONG — putting averaging_count on ac_voltage/resistance (datasheet doesn't list them)
```

## 8. Shared attributes on all applicable capabilities

```yaml
# instruments/audio_analyzer.yaml (under capabilities:)
# Input impedance applies to every measurement capability on the same input.
# It's a capability-level attribute (not a file-root attribute) because
# different capabilities on the same instrument can have different impedances.
- function: thd
  direction: input
  attributes:
    input_impedance: {value: 1000000, unit: ohm}
    input_capacitance: {value: 100, unit: pF}

- function: ac_voltage
  direction: input
  attributes:
    input_impedance: {value: 1000000, unit: ohm}   # repeated
    input_capacitance: {value: 100, unit: pF}       # repeated
```

## 9. Instrument-wide vs capability-level attributes

```yaml
# instruments/audio_analyzer.yaml (under attributes:)
# Instrument-wide facts → the file root attributes: (one place, not on capabilities)
# Capability-specific facts → that capability's attributes: (repeated on each
# capability they apply to)
#
# Instrument-wide (file root attributes:) — use range for low/high, value for scalars:
attributes:
  operating_temperature: {range: {low: 0, high: 55, unit: degC}}
  storage_temperature: {range: {low: -40, high: 71, unit: degC}}
  warmup_time: {value: 900, unit: s}
#
# WRONG — _min/_max suffix pairs:
#   operating_temp_min: {value: 0, unit: degC}
#   operating_temp_max: {value: 55, unit: degC}
#
# Capability-level (on each capability):
#   input_impedance, input_capacitance, sample_rate, bandwidth
#   residual_distortion (specific to distortion measurement)
```

The file-root attribute names conventionally used are listed under [Board-level `attributes:`](schema.md#board-level-attributes-file-root).

## 10. Conditional attributes — use bands, not name-encoded keys

```yaml
# instruments/keysight_34461a.yaml (under capabilities[]:)
# Datasheet: Test current depends on resistance range
#   100 Ω range: 1 mA
#   1 kΩ range: 1 mA
#   10 kΩ range: 100 µA
#   100 kΩ range: 10 µA
#   1 MΩ range: 5 µA
#   10 MΩ range: 500 nA
#
# WRONG — keys that encode the range in the name:
#   test_current_100ohm: {value: 0.001, unit: A}
#   test_current_10kohm: {value: 0.0001, unit: A}
#   test_current_1mohm: {value: 0.000005, unit: A}
#
# RIGHT — conditional attribute with bands. The range control sits on the
# same capability, so each when: key names a control that exists there:
controls:
  range:
    options: [100, 1000, 10000, 100000, 1000000, 10000000]
    unit: ohm
attributes:
  test_current:
    value: 0.001              # default / best-case
    unit: A
    bands:
      - when: {range: 100}
        value: 0.001
      - when: {range: 1000}
        value: 0.001
      - when: {range: 10000}
        value: 0.0001
      - when: {range: 100000}
        value: 0.00001
      - when: {range: 1000000}
        value: 0.000005
      - when: {range: 10000000}
        value: 0.0000005
```

Put a conditional attribute on the capability, next to the control it depends on. The `when` keys name signals, conditions or controls on the same capability, under the same rules as signal SpecBands. A band on a file-root `attributes:` entry has no capability beside it, so there is nothing for its `when:` keys to name.

## 11. Comments — never put spec data in comments

```yaml
# instruments/audio_analyzer.yaml (under capabilities[]:)
# WRONG — spec value hidden in a comment:
signals:
  distortion:
    accuracy: {absolute: 1.5, unit: dB}  # 100 Hz–20 kHz

```

```yaml
# instruments/audio_analyzer.yaml (under capabilities[]:)
# RIGHT — frequency range in conditions, not comment:
signals:
  distortion:
    accuracy: {absolute: 1.5, unit: dB}
conditions:
  fundamental_frequency:
    range: {low: 100, high: 20000, unit: Hz}
```

This is the [comments policy](schema.md#comments-policy) in practice.

## 12. Condition ranges must match the datasheet

```yaml
# instruments/audio_analyzer.yaml (under capabilities[]:)
# Datasheet says THD+N accuracy applies to "100 Hz to 20 kHz"
# WRONG:
conditions:
  fundamental_frequency:
    range: {low: 20, high: 20000, unit: Hz}   # low edge should be 100 Hz

```

```yaml
# instruments/audio_analyzer.yaml (under capabilities[]:)
# RIGHT:
conditions:
  fundamental_frequency:
    range: {low: 100, high: 20000, unit: Hz}  # matches datasheet
```

## 13. Resolution — match signal unit

```yaml
# instruments/audio_analyzer.yaml (under capabilities[]:)
# Datasheet: "Resolution: 0.0001% or 0.00001 dB"
# Signal uses dB → use dB form:
signals:
  distortion:
    range: {low: -120, high: 0, unit: dB}
    resolution: {value: 0.00001, unit: dB}

```

```yaml
# instruments/audio_analyzer.yaml (under capabilities[]:)
# Signal uses % → use % form:
signals:
  distortion:
    range: {low: 0, high: 100, unit: "%"}
    resolution: {value: 0.0001, unit: "%"}
```

## 14. Redundant SpecBands — don't repeat top-level accuracy

```yaml
# instruments/audio_analyzer.yaml (under capabilities[]:)
# If there's only one accuracy spec across the whole frequency range,
# just use the top-level accuracy. Don't create a SpecBand that
# duplicates it.
#
# WRONG — redundant SpecBand:
signals:
  distortion:
    accuracy: {absolute: 0.8}
    bands:
      - when:
          fundamental_frequency: {low: 20, high: 20000, unit: Hz}
        accuracy: {absolute: 0.8}  # same as top-level

```

```yaml
# instruments/audio_analyzer.yaml (under capabilities[]:)
# RIGHT — just use top-level, no SpecBand needed:
signals:
  distortion:
    accuracy: {absolute: 0.8}
    # No bands needed — accuracy doesn't vary
```

## See also

**Related quadrants:**

- [Instrument definition schema](schema.md) — field definitions and the decision tree these recipes apply
- [Concepts → Capabilities](../../concepts/configuration/capabilities.md) — why definitions are shaped this way, and how matching reads them
- [Tutorial → Capability matching](../../tutorial/08-capabilities.md) — introduces instrument definitions
- [How-to → Datasheet to test](../../how-to/instruments/datasheet-to-test.md) — the workflow that writes this YAML
- [How-to → Instruments](../../how-to/instruments/index.md) — how-to entry point for this category
- [Models reference → InstrumentDefinition](../data/models.md#instrumentdefinition) — the model behind the file
