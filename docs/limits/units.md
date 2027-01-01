# Units

A unit is the symbol that says what a number is in, such as `V` or `mV`. You write it on a limit, and it is saved with the reading.

TesterKit has a list of units, so a misspelled one in a file is found before the run. In a call without a limit it only gives a warning.

## Unit

This limit, for the output ripple of a board, is in millivolts, peak to peak. [Vary a limit](vary-a-limit.md#sequence-bands) shows the test and the classes that stand in for its instruments:

```yaml
# sequences/ripple.yaml
steps:
  - name: ripple
    test: tests/test_ripple.py::test_ripple
    sweeps:
      - {temperature: [85]}
    limits:
      ripple: {high: 50, unit: mVpp}
```

The test says the reading's unit in the call, `verify("ripple", scope.measure_ripple(), unit="Vpp")`. **When the reading and the limit differ only in the prefix, the limit is converted to the reading's unit,** here to 0.05 Vpp. A reading of 0.062 Vpp fails, and is saved as 0.062 Vpp beside the limit 0.05:

```text
Measurements:
  ripple: 0.062 Vpp [failed]  limit <= 0.05  at temperature=85
```

The call's unit is `unit=`, or else the unit of the limit in the same call. It stays the reading's unit when a file replaces that limit. A side without a unit takes the other's. **A reading without a unit takes the limit's, so TesterKit can't notice that the instrument returned volts.** Say the unit in the call.

Every other difference is an error:

- **Two units that don't convert,** such as `V` and `A`, `V` and `Vpp`, `degC` and `K` or `dB` and `dBm`. The reading is saved and the step is errored.
- **A reading without a unit under limits that state two,** such as `mA` in the marker and `uA` in the sequence, or `mV` in a limit beside a part in `V`. Write `unit=` in the call. This holds for a tolerance or guardband in `mV` on a part in `V` too, and for a limit that a `callable` returns. The part's unit is that of the characteristic the limit names, else of the one the reading is named after, else of the one the test is checking, when it is the same quantity. Where a test names several characteristics without a loop, or several share a pin, TesterKit can't tell which one a reading belongs to: write `unit=` in the call.

`measure` follows the same rules when it has a limit. In a [prompt](../tests/prompts.md) for a number, the prompt's `unit` is the reading's.

A limit from the [part](../parts/parts.md) is in the unit of its characteristic, or of its band when the characteristic states none. A limit with its own numbers beside `characteristic` and no `unit` is in that unit too. A `unit` beside `tolerance_abs` or `guardband_abs` says what that amount is in, and it is converted. A `unit` that has no effect, beside `callable`, or beside `characteristic` alone or with only `tolerance_pct`, is refused.

These are the units, exactly as written:

| Quantity | Units |
|---|---|
| Voltage, peak to peak | `V`, `Vpp` |
| Voltage change over time | `V/s` |
| Current | `A` |
| Resistance, conductance | `ohm`, `S` |
| Capacitance, inductance | `F`, `H` |
| Power | `W` |
| Level, power level | `dB`, `dBm` |
| Frequency, sample rate | `Hz`, `Sa/s` |
| Time | `s`, `d` |
| Temperature | `degC`, `degF`, `K` |
| Ratio; `one` is a plain number | `%`, `ppm`, `one` |
| Line and load regulation | `%/V`, `%/A` |
| Temperature coefficient | `%/degC`, `ppm/degC` |
| Humidity | `%RH` |
| Length, volume, angle | `m`, `L`, `deg` |
| Illuminance | `lx` |

For an RMS voltage, write `V`. In a file you can also write `Ω`, `°C`, `%/°C`, `ppm/°C` and `l`. They are saved as `ohm`, `degC`, `%/degC`, `ppm/degC` and `L`.

A limit in one of the regulation or coefficient units judges a reading in the same unit. `%/degC` and `ppm/degC` don't convert into each other, as `%` and `ppm` don't.

## Prefixes

These prefixes go in front of a unit: `p`, `n`, `u` or `µ`, `m`, `k`, `M`, `G`, `T`. Examples are `mV`, `kHz` and `MSa/s`. `mV` is a thousandth of a volt and `MV` a million volts.

These units take no prefix: `V/s`, `d`, `degC`, `degF`, `K`, `deg`, `%`, `ppm`, `%/V`, `%/A`, `%/degC`, `ppm/degC`, `%RH`, `dB`, `dBm` and `one`.

A [bound with a prefix](condition-names.md#condition) in the condition of a [band](bands.md), a row of a limit, is converted too.

## Project units

Add a unit that is missing in `testerkit.yaml`, the [project file](../reference/project-file.md):

```yaml
# testerkit.yaml
name: fan_board
units:
  rpm: {quantity: frequency}
```

`rpm` can then stand wherever a unit can. `quantity` is one of TesterKit's quantities. If you write one it doesn't have, the message lists them; pressure, for example, is missing. For a unit without a fitting quantity, use `dimensionless`.

A project unit has no conversion factor, because a wrong factor would change verdicts without a message. It takes no prefix: write `krpm` as an entry of its own. A symbol TesterKit already has, also with a prefix, such as `mV`, is refused.

## Unknown units

In a sequence or a [profile](../profiles/profiles.md), an unknown unit stops the run before the first test. `testerkit validate` finds it too:

```text
sequences/ripple.yaml: steps.ripple.limits.ripple.unit: unknown unit 'mvpp'
  Fix: add it under `units:` in testerkit.yaml
```

Upper and lower case count, so `mvpp` isn't `mVpp`. For the marker on a test, the run stops too, and the message names the test, the measurement and the field.

In a `verify` or `measure` call with a limit, or in a limit returned by a [limit function](limit-functions.md), TesterKit can't judge an unknown unit. The reading is saved as written and the step is errored:

```text
unknown unit 'Vv'; did you mean 'V'? Otherwise add it under `units:` in testerkit.yaml
```

Where a reading is only recorded, without a limit, an unknown unit gives a warning.

## Related pages

- [Units reference](../reference/units.md): all units and quantities.
- [Project file](../reference/project-file.md): all settings of the project.
