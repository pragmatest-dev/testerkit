# Bands

A band is a row of a limit that applies only under stated conditions, such as a ripple limit of 50 mV up to 50 °C and 80 mV above that.

A limit without bands is the same at every condition. For this ripple, it would have to be 80 mV everywhere, and a board with 70 mV at room temperature would pass. When a limit is the same at every condition you test, you don't need bands.

## Band

This [sequence](../sequences/sequences.md) measures the output ripple of a board at 25 and 85 °C:

```yaml
# sequences/ripple.yaml
steps:
  - name: ripple_over_temperature
    test: tests/test_ripple.py::test_ripple
    sweeps:
      - {temperature: [25, 85]}
    limits:
      ripple:
        unit: Vpp
        bands:
          - when: {temperature: {high: 50}}
            high: 0.05
          - when: {temperature: {low: 50, high: 85, comparator: GTLE}}
            high: 0.08
```

- `temperature` is the condition, here in °C. The [sweep](../tests/sweeps.md) runs the test once with each value and passes the value to the test.
- `ripple` is the name of the [measurement](../tests/measurements.md). The test, in `tests/test_ripple.py`, sets the temperature and takes the reading with `verify("ripple", ...)`, TesterKit's function to judge a reading. [Vary a limit](vary-a-limit.md) has the test and the classes that stand in for its instruments.
- `when` states the conditions of a band. `high` is the limit under them, in volts, peak to peak (`Vpp`).
- `GTLE` means above `low` and at most `high`, so 50 belongs to the first band.

Each reading is judged by the band for its temperature:

```text
Measurements:
  ripple: 0.031 Vpp [passed]  limit <= 0.05  at temperature=25
  ripple: 0.062 Vpp [passed]  limit <= 0.08  at temperature=85
```

**Every band is a complete limit.** It takes nothing from the other bands or from the fields beside `bands`. A band that leaves out `low` has no lower limit, and `low: null` means the same:

```yaml
# sequences/rail.yaml (under limits:)
rail:
  unit: V
  low: 3.2
  high: 3.4
  bands:
    - when: {temperature: 85}
      high: 3.5
```

At 85 °C, the limit is at most 3.5 V. At every other temperature, it is 3.2 to 3.4 V.

Write in each band what it needs: `low`, `high`, `nominal`, a tolerance, a [guardband](guardbands.md), a [comparator](comparators.md), a `spec_ref` or a `characteristic`. A band that states nothing to judge by, such as a guardband alone, is refused when the file is loaded, and so are bands inside a band. So is a band with only a tolerance where `characteristic` stands beside `bands`: name it in the band.

- **`unit` is the exception.** Written beside `bands`, it holds for every band. A band can have a `unit` of its own that differs only in the prefix, such as `mV` under `V`. All numbers of that band are then in it. A limit that a [function](limit-functions.md) returns is in the `unit` beside `bands` when it states none, and is converted to it when it states another prefix. See [Units](units.md).
- **A band with `characteristic` alone is the [part's limit](spec-limits.md)** at these conditions, in the part's unit. If the part gives only a `high`, the limit has only a `high`. A guardband or tolerance in the band applies to it.

You can write bands on a step, at the top of a sequence, in a [profile](../profiles/profiles.md) and in the marker on a test. A limit in the `verify` call can't have them. At the top of a sequence, **every step has to supply the condition**, also one that doesn't take this measurement.

## Condition match

A band applies when all the conditions in its `when` hold:

| `when` | Holds for |
|---|---|
| `{temperature: {low: 0, high: 50}}` | 0 to 50, both ends included |
| `{temperature: {low: 50, comparator: GT}}` | above 50 |
| `{temperature: 25}` | exactly 25 |
| `{mode: [light, sleep]}` | either of these |
| `{mode: heavy, temperature: 85}` | both at once |

A range uses the same [comparators](comparators.md) as a limit. If both bands of the sequence above include 50, the file is refused:

```text
bands[0] and bands[1] overlap at temperature = 50, and neither lies inside the other
  Fix: make the shared edge belong to one row: write `comparator: GELT` on bands[0] (it ends at 50), or `GTLE` on bands[1] (it starts there)
```

`bands[0]` is the first band.

## Narrowest band

A band can lie inside another one. **The narrowest band that fits applies.** Here 25 °C is judged by 0.05, and -20 and 85 °C by 0.08:

```yaml
# sequences/ripple.yaml (under limits:)
ripple:
  unit: Vpp
  bands:
    - when: {temperature: {low: -40, high: 85}}
      high: 0.08
    - when: {temperature: {low: 0, high: 50}}
      high: 0.05
```

With several conditions, a band is narrower if everything it holds for is also in the other band. Beside a band for `{mode: heavy}`, one for `{mode: heavy, temperature: 85}` is narrower, so it applies at 85 °C in that mode. A band for `{mode: sleep}` is narrower than one for `{mode: [light, sleep]}`.

The order of the bands has no effect, because moving lines in a file must not change a verdict. For the same reason, two bands that overlap only in part are refused, as are two with the same conditions: neither is the narrower one.

## No matching band

If no band fits, that is an error. A gap in the limits must not pass a board.

In a sequence, TesterKit compares the values of the sweep with the bands before the first test. With 105 added to the sweep above, the run stops:

```text
no band of limit `ripple` holds the planned vector temperature=105; the bands apply when: {temperature: {high: 50}}, {temperature: {low: 50, high: 85, comparator: GTLE}}
  Fix: add a band whose `when:` covers it, or give the limit its own low/high
```

A vector is one set of conditions from the sweep. Without a sequence, the error comes at the reading: it is saved without a limit, as errored, and so is the test.

## Fallback value

The fields beside `bands` are a complete limit of their own. It applies only when no band fits. `unit` can stand there alone. Any other field there, such as a guardband, `spec_ref`, comparator or tolerance, has to belong to a limit that can judge, or the file is refused:

```yaml
# sequences/ripple.yaml (under limits:)
ripple:
  unit: Vpp
  high: 0.1
  bands:
    - when: {temperature: {high: 50}}
      high: 0.05
```

```text
Measurements:
  ripple: 0.031 Vpp [passed]  limit <= 0.05  at temperature=25
  ripple: 0.062 Vpp [passed]  limit <= 0.1  at temperature=105
```

With a fallback, a gap between the bands is no longer an error.

## Related pages

- [Condition names](condition-names.md): where the value of a condition comes from.
- [Vary a limit](vary-a-limit.md): write bands and check them.
- [Characteristics](../parts/characteristics.md): bands in the part.
- [Policies](../profiles/policies.md#instrument-coverage): the separate check of your instruments' accuracy bands.
