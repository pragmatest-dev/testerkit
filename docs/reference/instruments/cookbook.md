# Instrument definition cookbook

Worked recipes for the recurring datasheet shapes you'll meet when authoring an instrument definition in `instruments/`. One recipe per shape — each names the antipattern and the right YAML side-by-side. Read the [instrument definition schema reference](schema.md) first for the field definitions and the "what goes WHERE" decision tree, then come here for the worked YAML.

Blocks that start at `signals:`, `conditions:`, `controls:` or `attributes:` are fragments: they sit inside one entry of a definition's `capabilities:` list (next to its `function:` and `direction:`), or at the file root for `attributes:`.

## 1. Accuracy by frequency band → SpecBands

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

## 2. Multi-row performance table → SpecBands (NEVER flat attributes)

Any table where a value varies by a condition MUST become SpecBands on a signal.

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
# RIGHT — SpecBands on a signal (every when: key is a declared sibling;
# the acquisition_mode control matches by option value, not a range):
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

Same pattern applies to sweep time, settling time, or ANY table with rows:

```yaml
# instruments/keysight_34461a.yaml (under capabilities[]:)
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
# instruments/keysight_34461a.yaml (under attributes:)
# Datasheet: "Residual distortion: 0.004% or −87 dB"
# These are alternate representations of the same fixed hardware floor.
# Create BOTH as attributes:
attributes:
  residual_distortion_pct: {value: 0.004, unit: "%"}
  residual_distortion_dB: {value: -87, unit: dB}
```

## 4. Accuracy with unit different from signal

```yaml
# instruments/keysight_34461a.yaml (under capabilities[]:)
# When the datasheet specifies accuracy in DIFFERENT units than the signal range,
# add `unit:` to AccuracySpec. This applies to ANY measurement where accuracy
# is expressed in a different unit system than the signal itself.
#
# Common cases:
#   - Distortion in % but accuracy in dB
#   - Power in W but accuracy in dBm
#   - Gain in V/V but accuracy in dB
#
# Example: signal range in percent, accuracy specified as ±0.8 dB
signals:
  distortion:
    range: {low: 0, high: 100, unit: "%"}
    accuracy: {absolute: 0.8, unit: dB}
    resolution: {value: 0.0001, unit: "%"}

```

```yaml
# instruments/keysight_34461a.yaml (under capabilities[]:)
# Example: signal in watts, accuracy in dBm
signals:
  power:
    range: {low: 0, high: 10, unit: W}
    accuracy: {absolute: 0.5, unit: dBm}
```

## 5. Use typed models — NEVER flatten structured values into attributes

These structured values have dedicated models — `AccuracySpec`, `ResolutionSpec`, `RangeSpec`. If a datasheet value fits one, use it — don't store it as a flat `Attribute`.

```yaml
# instruments/keysight_34461a.yaml (under capabilities[]:)
# Datasheet: "Frequency Accuracy: ±0.01% of reading"
# This is an AccuracySpec (pct_reading). NEVER flatten it.
#
# WRONG — flat attribute:
attributes:
  frequency_accuracy_pct_reading: {value: 0.01, unit: "%"}
#
# RIGHT — if a frequency signal exists on this capability:
signals:
  frequency:
    accuracy: {pct_reading: 0.01}
```

If no frequency signal exists (subsystem spec), keep it as an attribute, but the name must NOT encode the accuracy type:

```yaml
# instruments/keysight_34461a.yaml (under attributes:)
attributes:
  frequency_accuracy: {value: 0.01, unit: "%"}
```

```yaml
# instruments/keysight_34461a.yaml (under capabilities[]:)
# Datasheet: "Resolution: 6.5 digits"
# This is a ResolutionSpec. NEVER flatten it.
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

## 6. Ranges → conditions (NOT flat attribute pairs)

```yaml
# instruments/keysight_34461a.yaml (under capabilities[]:)
# Datasheet: "Harmonic Frequency Range: 40 Hz–50 kHz"
# This is a range that bounds where the instrument operates.
# Schema: "Frequency range, bandwidth" → conditions.X.range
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

## 7. Shared controls — follow the datasheet's "applies to" EXACTLY

```yaml
# instruments/keysight_34461a.yaml (under capabilities:)
# A datasheet lists each user-selectable setting against the functions it
# applies to. Put each control ONLY on the listed capabilities — match what
# the datasheet states, don't guess.
#
# Example — settings and the functions they apply to:
#   range → all: dc_voltage, ac_voltage, resistance
#   filter_type → ac_voltage, resistance only
#   averaging_count → dc_voltage only
#
# RIGHT — each control appears ONLY where the datasheet lists it:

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

## 8. Shared attributes on ALL applicable capabilities

```yaml
# instruments/keysight_34461a.yaml (under capabilities:)
# Input impedance applies to ALL measurement capabilities on the same input.
# It's a capability-level attribute (not a root-level attribute) because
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

## 9. Board-level vs capability-level attributes

```yaml
# instruments/keysight_34461a.yaml (under attributes:)
# Device-wide facts → the definition's root attributes: (ONE place, not on capabilities)
# Capability-specific facts → capability attributes (repeated on each applicable cap)
#
# Board-level (root attributes:) — use range for low/high, value for scalars:
attributes:
  operating_temperature: {range: {low: 0, high: 55, unit: degC}}
  storage_temperature: {range: {low: -40, high: 71, unit: degC}}
  weight: {value: 157}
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

## 10. Conditional attributes — use specs, NOT name-encoded keys

```yaml
# instruments/keysight_34461a.yaml (under attributes:)
# Datasheet: Test current depends on resistance range
#   100 Ω range: 1 mA
#   1 kΩ range: 1 mA
#   10 kΩ range: 100 µA
#   100 kΩ range: 10 µA
#   1 MΩ range: 5 µA
#   10 MΩ range: 500 nA
#
# WRONG — name-encoded antipattern:
#   test_current_100ohm: {value: 0.001, unit: A}
#   test_current_10kohm: {value: 0.0001, unit: A}
#   test_current_1mohm: {value: 0.000005, unit: A}
#
# RIGHT — conditional attribute with bands:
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

The `when` keys reference siblings (signals, conditions, or controls) on the same capability — same rules as signal SpecBands.

## 11. Comments — never put spec data in comments

```yaml
# instruments/keysight_34461a.yaml (under capabilities[]:)
# WRONG — spec value hidden in a comment:
signals:
  distortion:
    accuracy: {absolute: 1.5, unit: dB}  # 100 Hz–20 kHz

```

```yaml
# instruments/keysight_34461a.yaml (under capabilities[]:)
# RIGHT — frequency range in conditions, not comment:
signals:
  distortion:
    accuracy: {absolute: 1.5, unit: dB}
conditions:
  fundamental_frequency:
    range: {low: 100, high: 20000, unit: Hz}
```

## 12. Condition ranges must match the datasheet

```yaml
# instruments/keysight_34461a.yaml (under capabilities[]:)
# Datasheet says THD+N accuracy applies to "100 Hz to 20 kHz"
# WRONG:
conditions:
  fundamental_frequency:
    range: {low: 20, high: 20000, unit: Hz}   # 20 Hz is wrong!

```

```yaml
# instruments/keysight_34461a.yaml (under capabilities[]:)
# RIGHT:
conditions:
  fundamental_frequency:
    range: {low: 100, high: 20000, unit: Hz}  # matches datasheet
```

## 13. Resolution — match signal unit

```yaml
# instruments/keysight_34461a.yaml (under capabilities[]:)
# Datasheet: "Resolution: 0.0001% or 0.00001 dB"
# Signal uses dB → use dB form:
signals:
  distortion:
    range: {low: -120, high: 0, unit: dB}
    resolution: {value: 0.00001, unit: dB}

```

```yaml
# instruments/keysight_34461a.yaml (under capabilities[]:)
# Signal uses % → use % form:
signals:
  distortion:
    range: {low: 0, high: 100, unit: "%"}
    resolution: {value: 0.0001, unit: "%"}
```

## 14. Redundant SpecBands — don't repeat top-level accuracy

```yaml
# instruments/keysight_34461a.yaml (under capabilities[]:)
# If there's only ONE accuracy spec across the whole frequency range,
# just use the top-level accuracy. Do NOT create a SpecBand that
# duplicates it.
#
# WRONG — vacuous SpecBand:
signals:
  distortion:
    accuracy: {absolute: 0.8}
    bands:
      - when:
          fundamental_frequency: {low: 20, high: 20000, unit: Hz}
        accuracy: {absolute: 0.8}  # same as top-level!

```

```yaml
# instruments/keysight_34461a.yaml (under capabilities[]:)
# RIGHT — just use top-level, no SpecBand needed:
signals:
  distortion:
    accuracy: {absolute: 0.8}
    # No bands needed — accuracy doesn't vary
```


## See also

**Related quadrants:**

- [Concepts](../../concepts/index.md) — concepts entry point for this category
- [How-to → Instruments](../../how-to/instruments/index.md) — how-to entry point for this category
- [Integration](../../integration/index.md) — integration entry point for this category
- [Tutorial](../../tutorial/index.md) — tutorial entry point for this category
