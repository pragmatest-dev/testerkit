# Units

A unit is the symbol that says what a number is in, such as `V` or `mV`. You write it on a limit, and it is saved with the reading.

TesterKit has a list of units, so a misspelled one in a file is found before the run. In a `verify` call it only gives a warning.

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

**TesterKit doesn't convert the reading.** It compares the numbers. If the oscilloscope returns volts, 62 mV is the number 0.062, which is less than 50, so the reading passes and is saved with the wrong unit:

```text
Measurements:
  ripple: 0.062 mVpp [passed]  limit <= 50  at temperature=85
```

Convert in the test, for example with `verify("ripple", scope.measure_ripple() * 1000)`, or write the limit in volts: `{high: 0.05, unit: Vpp}`.

`verify` and `measure` also take a unit, for a limit that has none: `verify("ripple", reading, unit="Vpp")`. If that unit differs from the one in a limit in the same call, `verify` stops with an error. **A different unit in a limit from a file isn't noticed:** the numbers are compared, and the unit of the call is saved.

A limit from the [part](../parts/parts.md) takes the unit of its characteristic. Only a limit with a tolerance can state another.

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
| Humidity | `%RH` |
| Length, volume, angle | `m`, `L`, `deg` |
| Illuminance | `lx` |

For an RMS voltage, write `V`. In a file you can also write `Ω`, `°C` and `l`. They are saved as `ohm`, `degC` and `L`.

## Prefixes

These prefixes go in front of a unit: `p`, `n`, `u` or `µ`, `m`, `k`, `M`, `G`, `T`. Examples are `mV`, `kHz` and `MSa/s`. `mV` is a thousandth of a volt and `MV` a million volts.

These units take no prefix: `V/s`, `d`, `degC`, `degF`, `K`, `deg`, `%`, `ppm`, `%RH`, `dB`, `dBm` and `one`.

The condition of a [band](bands.md), a row of a limit, is an exception to the rule that nothing is converted: [a bound with a prefix](condition-names.md#condition) is.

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

Upper and lower case count, so `mvpp` isn't `mVpp`. For the marker on a test, the run stops as well, and the message is at the end of a long error output.

In a `verify` call, an unknown unit gives a warning. The reading is judged and saved with the unit as written:

```text
ConfigWarning: verify('ripple'): unknown unit 'Vv'; did you mean 'V'? Otherwise add it under `units:` in testerkit.yaml. Recorded as written.
```

A unit returned by a [limit function](limit-functions.md) isn't checked.

## Related pages

- [Units reference](../reference/units.md): all units and quantities.
- [Project file](../reference/project-file.md): all settings of the project.
