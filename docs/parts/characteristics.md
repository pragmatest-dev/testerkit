# Characteristics

A characteristic is one specified property of a [part](parts.md), such as "the output is 3.3 V ± 2 %, at the pin TP_VOUT".

Limits, test steps and saved readings refer to it by name. Without it, each limit has its own copy of the numbers, and a reading doesn't say which specified value it checks.

## Characteristic

This is the 3.3 V rail from the [`05-part-spec` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/05-part-spec), with an accuracy and a source added:

```yaml
# parts/buck_3v3.yaml (under characteristics:)
rail_3v3:
  function: dc_voltage
  direction: output
  unit: V
  pin: TP_VOUT
  datasheet_ref: "Table 1, output voltage"
  bands:
    - nominal: 3.3
      accuracy: {pct_reading: 2}
```

- `rail_3v3` is the name you choose.
- `pin` is where the value applies. It is a name under `pins` in the same file. A characteristic needs a [pin, net or signal group](pins.md#characteristic-location).
- `bands` holds the value, here for all conditions.
- `datasheet_ref` is a text that says where the value comes from. A reading can [save it as `spec_ref`](../limits/spec-limits.md#saved-link).

## Function and direction

`function` is the kind of quantity, such as `dc_voltage`, `dc_current` or `frequency`. It comes from a [fixed list](../reference/value-lists.md).

`direction` is seen from the part:

| Direction | Meaning | Example |
|---|---|---|
| `output` | the part supplies it | a 3.3 V rail |
| `input` | the part takes it | the 5 V supply, or the current it draws |
| `bidir` | both | a battery terminal |
| `transform` | the signal passes through the part | an amplifier |

An instrument's [capability](../stations/capabilities.md) has the same two settings, seen from the instrument. When stations are compared with a part, an `output` of the part needs an instrument's `input`, and the reverse. `bidir` needs `bidir`, and `transform` needs `transform`. An instrument that is `bidir`, such as a source-measure unit, fits every direction.

## Specified value

The value stands under the characteristic's `bands`, for [limits](../limits/spec-limits.md). [Matching](../stations/matching.md) stations to the part reads it there too:

```yaml
# parts/buck_3v3.yaml (under characteristics:)
rail_3v3:
  function: dc_voltage
  direction: output
  unit: V
  pin: TP_VOUT
  bands:
    - nominal: 3.3
      accuracy: {pct_reading: 2}
```

Under `signals`, a `value` or a `range` states what only the equipment needs, such as a range wider than any band. Matching compares both.

A band takes these values, each in the `unit` of the characteristic. A band can have a `unit` of its own that differs only in the prefix, and so can its `accuracy`: `nominal: 3.3` with `accuracy: {absolute: 50, unit: mV}` gives 3.25 to 3.35 V. A unit that doesn't convert, such as `mA` on a characteristic in `V`, is refused when the file is loaded.

| Key | What it is | In a limit |
|---|---|---|
| `low`, `high` | the minimum and maximum in the datasheet | the ends of the limit |
| `nominal` | the value the design aims at | judges only with a tolerance in the limit, or with `accuracy` |
| `typical` | what most units show | a note; it never judges |
| `accuracy` | the allowed deviation around `nominal`, in percent (`pct_reading`) or as a fixed amount (`absolute`) | `nominal` ± `accuracy` |

A band states `low` / `high` or `accuracy`, not both. `accuracy` needs a numeric `nominal`, and `nominal` can't lie outside the band's own `low` and `high`. A band of a part has no `value` or `range`, and a part file has no `qualifier`, also not under `signals`. A file that breaks one of these rules isn't loaded.

## Conditions

A specified value can depend on a condition, such as a temperature. For limits, state it in the `when` of a [band](#bands).

A condition that matters only for the equipment goes under `conditions`, such as the frequency of a ripple voltage. Matching compares both, except [temperature and humidity](../stations/matching.md#temperature-and-humidity), which are the unit's. [Matching reports](../stations/matching.md#unchecked-conditions) a condition that the instrument's data doesn't cover.

A characteristic also accepts `controls` and `attributes`, as an instrument's capability does. In a part, matching doesn't compare them, and no limit is calculated from them.

## Bands

A band is one row of the datasheet table, and it is complete: it takes no value from another band. A band with only `high` has no lower limit. Here the output may deviate more when the board is hot:

```yaml
# parts/buck_3v3.yaml (under characteristics:)
rail_3v3:
  function: dc_voltage
  direction: output
  unit: V
  pin: TP_VOUT
  bands:
    - when: {temperature: {low: 0, high: 60, unit: degC}}
      nominal: 3.3
      accuracy: {pct_reading: 2}
    - when: {temperature: {low: 60, high: 85, unit: degC, comparator: GTLE}}
      nominal: 3.3
      accuracy: {pct_reading: 3}
```

`temperature` is a [condition name](../limits/condition-names.md), which the test step has to supply, for example with a [sweep](../tests/sweeps.md). `GTLE` means above 60 and up to 85, so 60 belongs to the first band. [Describe a part](describe-a-part.md#check) shows the resulting limits.

If a step of a sequence sweeps a temperature that no band covers, such as 105, the run stops before the first test, and `testerkit validate` reports it. Without a sequence, the step is errored when the reading is judged. The rules for overlaps and for the narrowest band are those of [limit bands](../limits/bands.md).

## Step characteristics

With a [fixture](../fixtures/fixtures.md), the file that says how the unit is wired, a test can loop over the wires to a characteristic's pins:

```yaml
# sequences/rail.yaml (under steps:)
- name: rail_within_spec
  test: tests/test_rail.py::test_rail_within_spec
  characteristics: [rail_3v3]
  limits:
    rail_3v3: {tolerance_pct: 2}
```

In the test, the argument `connections`, from TesterKit, then holds the connection to `TP_VOUT`. See [Use connections in a test](../fixtures/use-connections.md).

`characteristics` says at which pins the step's loop measures. A limit only judges: one that names a characteristic adds no pin to the loop. A test can also name the characteristic itself, with `connections.for_characteristic("rail_3v3")`, and the step then lists none.

## Related pages

- [Spec limits](../limits/spec-limits.md): how a limit is calculated from the value.
- [Pins](pins.md): where a characteristic applies.
- [Part file](../reference/part-file.md): every setting.
