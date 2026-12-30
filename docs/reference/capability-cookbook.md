# Capability examples

Datasheet lines and the [capability](../stations/capabilities.md) entries that hold them, by type of instrument. [Write a definition](../stations/write-a-definition.md) shows where the entries go, and [Instrument definition file](instrument-file.md) lists every key.

The instruments and values are made up. Copy the form of an entry and put in the values of your own datasheet. `testerkit validate` checks the file; it can't tell whether a value matches the datasheet.

| The datasheet states | Key |
|---|---|
| what can be measured or supplied, from lowest to highest | `range` of a signal |
| "± 0.05 % of reading + 0.01 % of range" | `accuracy` of the signal |
| digits, bits or the smallest step | `resolution` of the signal |
| a surrounding state in which the values hold, such as a frequency or a temperature | `conditions` |
| a setting you choose, such as a filter | `controls` |
| a value that differs by condition or setting | `bands` |
| a fixed fact, such as an input impedance | `attributes` |

A name can be a signal, a condition or a control of one capability, and only one of them.

Facts about the whole instrument go under `attributes` at the top level of the file:

```yaml
# instruments/meter.yaml (under attributes:)
operating_temperature: {range: {low: 0, high: 55, unit: degC}}
warmup_time: {value: 1800, unit: s}
```

You choose the names. Usual ones are `operating_temperature`, `storage_temperature`, `operating_humidity`, `warmup_time`, `calibration_interval`, `weight`, `pollution_degree` and names that start with `dimension_`.

## Meters

### Accuracy by frequency

> AC voltage to 750 V, 6½ digits. 20 Hz to 100 Hz: ± (0.1 % of reading + 0.02 % of range). 100 Hz to 20 kHz: ± (0.05 % + 0.01 %). 20 kHz to 100 kHz: ± (0.2 % + 0.05 %).

```yaml
# instruments/meter.yaml (under capabilities:)
- function: ac_voltage
  direction: input
  signals:
    voltage:
      range: {low: 0, high: 750, unit: V}
      resolution: {digits: 6.5}
      bands:
        - when: {frequency: {low: 20, high: 100, comparator: GELT, unit: Hz}}
          accuracy: {pct_reading: 0.1, pct_range: 0.02}
        - when: {frequency: {low: 100, high: 20000, comparator: GELT, unit: Hz}}
          accuracy: {pct_reading: 0.05, pct_range: 0.01}
        - when: {frequency: {low: 20000, high: 100000, unit: Hz}}
          accuracy: {pct_reading: 0.2, pct_range: 0.05}
  conditions:
    frequency:
      range: {low: 20, high: 100000, unit: Hz}
```

A comparator names the low edge and then the high one: `G` or `L` for greater or less, then `E` with the edge or `T` without it. So `GELT` includes the low edge and leaves out the high one, so 100 Hz belongs to one band. Without it, the file is refused, because two bands claim the same frequency.

### Reading rate by setting

> Slow filter: 2.5 readings/s. Fast filter: 50 readings/s.

```yaml
# instruments/meter.yaml (under capabilities:)
- function: ac_current
  direction: input
  signals:
    current:
      range: {low: 0, high: 3, unit: A}
    reading_rate:
      range: {low: 2.5, high: 50, unit: Hz}
      bands:
        - when: {filter: slow}
          value: 2.5
        - when: {filter: fast}
          value: 50
  controls:
    filter:
      options: [slow, fast]
```

A band can depend on a choice as well as on a range. Give it the option's own text.

### Input impedance by range

> Input impedance: 10 MΩ, or more than 10 GΩ on the 10 V range and below.

```yaml
# instruments/meter.yaml (under capabilities:)
- function: dc_voltage
  direction: input
  signals:
    voltage:
      range: {low: -1000, high: 1000, unit: V}
      accuracy: {pct_reading: 0.0035, pct_range: 0.0006}
  controls:
    measuring_range:
      options: [0.1, 1, 10, 100, 1000]
      unit: V
  attributes:
    input_impedance:
      unit: ohm
      bands:
        - when: {measuring_range: {low: 0.1, high: 10, unit: V}}
          value: 10000000000
        - when: {measuring_range: {low: 100, high: 1000, unit: V}}
          value: 10000000
```

An attribute has one value, one range or one list of options, or bands that each have one.

## Supplies and loads

### Output with programming accuracy

> 0 to 30 V, 0 to 3 A. Programming accuracy: ± (0.05 % + 10 mV), ± (0.2 % + 10 mA).

```yaml
# instruments/supply.yaml (under capabilities:)
- function: dc_voltage
  direction: output
  signals:
    voltage:
      range: {low: 0, high: 30, unit: V}
      accuracy: {pct_reading: 0.05, absolute: 0.01, unit: V}
    current:
      range: {low: 0, high: 3, unit: A}
      accuracy: {pct_reading: 0.2, absolute: 0.01, unit: A}
```

`direction: output` means that the instrument supplies the signal. The current belongs to the same capability, because it is the most the supply delivers at that voltage. `absolute` is the fixed part of the accuracy, in the unit beside it.

### Readback

> Readback accuracy: ± (0.05 % + 5 mV).

```yaml
# instruments/supply.yaml (under capabilities:)
- function: dc_voltage
  direction: input
  signals:
    voltage:
      range: {low: 0, high: 30, unit: V}
      accuracy: {pct_reading: 0.05, absolute: 0.005, unit: V}
```

A supply that also measures its output has a second entry with `direction: input`.

### Current by voltage

> 6 A up to 8 V, 3 A up to 20 V.

```yaml
# instruments/supply.yaml (under capabilities:)
- function: dc_current
  direction: output
  signals:
    current:
      range: {low: 0, high: 6, unit: A}
      bands:
        - when: {output_voltage: {low: 0, high: 8, comparator: GELE, unit: V}}
          range: {low: 0, high: 6, unit: A}
        - when: {output_voltage: {low: 8, high: 20, comparator: GTLE, unit: V}}
          range: {low: 0, high: 3, unit: A}
  controls:
    output_voltage:
      range: {low: 0, high: 20, unit: V}
```

`GTLE` leaves out the low edge, so 8 V belongs to the first band.

### Electronic load

> 0 to 150 V, 0 to 30 A, constant current or constant resistance.

```yaml
# instruments/load.yaml (under capabilities:)
- function: dc_current
  direction: input
  signals:
    current:
      range: {low: 0, high: 30, unit: A}
    voltage:
      range: {low: 0, high: 150, unit: V}
  controls:
    mode:
      options: [constant_current, constant_resistance]
```

A load takes current from the unit, so its direction is `input`.

## Sources

### Function generator

> Sine and square to 25 MHz, triangle to 200 kHz, 1 mVpp to 10 Vpp into 50 Ω.

```yaml
# instruments/generator.yaml (under capabilities:)
- function: waveform
  direction: output
  signals:
    voltage:
      range: {low: 0.001, high: 10, unit: Vpp}
    frequency:
      range: {low: 0.001, high: 25000000, unit: Hz}
      bands:
        - when: {shape: [sine, square]}
          range: {low: 0.001, high: 25000000, unit: Hz}
        - when: {shape: triangle}
          range: {low: 0.001, high: 200000, unit: Hz}
  controls:
    shape:
      options: [sine, square, triangle]
  attributes:
    output_impedance: {value: 50, unit: ohm}
```

### Source measure unit

> Sources ± 20 V and measures it with ± (0.015 % + 0.005 % of range).

```yaml
# instruments/smu.yaml (under capabilities:)
- function: dc_voltage
  direction: output
  signals:
    voltage:
      range: {low: -20, high: 20, unit: V}
- function: dc_voltage
  direction: input
  signals:
    voltage:
      range: {low: -20, high: 20, unit: V}
      accuracy: {pct_reading: 0.015, pct_range: 0.005}
```

## Scopes and digitizers

### Oscilloscope

> 4 channels, 200 MHz, 8 bits, 2 GSa/s, or 1 GSa/s with more than 2 channels in use. DC gain accuracy ± 3 % of full scale.

```yaml
# instruments/scope.yaml (under capabilities:)
- function: waveform
  direction: input
  channels: [CH1, CH2, CH3, CH4]
  signals:
    voltage:
      range: {low: -40, high: 40, unit: V}
      accuracy: {pct_range: 3}
      resolution: {bits: 8}
  controls:
    channels_in_use:
      range: {low: 1, high: 4}
  attributes:
    bandwidth: {value: 200000000, unit: Hz}
    sample_rate:
      unit: Sa/s
      bands:
        - when: {channels_in_use: {low: 1, high: 2}}
          value: 2000000000
        - when: {channels_in_use: {low: 3, high: 4}}
          value: 1000000000
```

The file lists `CH1` to `CH4` under `channels`, and the capability names the ones that have it.

### Digitizer

> ± 10 V, 16 bits, up to 1 MSa/s for each channel.

```yaml
# instruments/digitizer.yaml (under capabilities:)
- function: waveform
  direction: input
  signals:
    voltage:
      range: {low: -10, high: 10, unit: V}
      resolution: {bits: 16}
  controls:
    sample_rate:
      range: {low: 1, high: 1000000, unit: Sa/s}
```

Here the sample rate is a control, because you choose it. On the oscilloscope above it is a fact about the model.

## RF

### Power with accuracy in dB

> 100 kHz to 6 GHz, −130 to +20 dBm. Level accuracy: ± 0.5 dB up to 3 GHz, ± 0.9 dB above, typical.

```yaml
# instruments/rf_source.yaml (under capabilities:)
- function: rf_cw
  direction: output
  signals:
    power:
      range: {low: -130, high: 20, unit: dBm}
      bands:
        - when: {frequency: {low: 100000, high: 3000000000, unit: Hz}}
          accuracy: {absolute: 0.5, unit: dB}
        - when: {frequency: {low: 3000000000, high: 6000000000, comparator: GTLE, unit: Hz}}
          accuracy: {absolute: 0.9, unit: dB}
          qualifier: typical
  conditions:
    frequency:
      range: {low: 100000, high: 6000000000, unit: Hz}
```

`unit` in `accuracy` may differ from the signal's unit: a power in dBm is off by some dB. `qualifier: typical` marks a value that the maker doesn't guarantee.

### Fixed value in two units

> Residual distortion: 0.004 % (−87 dB).

```yaml
# instruments/analyzer.yaml (under capabilities:)
- function: thd
  direction: input
  signals:
    distortion:
      range: {low: 0, high: 100, unit: "%"}
      accuracy: {absolute: 0.8, unit: dB}
  attributes:
    residual_distortion_pct: {value: 0.004, unit: "%"}
    residual_distortion_db: {value: -87, unit: dB}
```

## Related pages

- [Capabilities](../stations/capabilities.md): what each part of an entry means.
- [Matching](../stations/matching.md): how the entries decide which bench can test a part.
- [Value lists](value-lists.md): every function, direction and qualifier.
