# Guardbands

A guardband is a margin that makes a [limit](limits.md) tighter than the specification, to allow for measurement error. For example, a rail specified up to 3.366 V is accepted only up to 3.3594 V.

An instrument's error can make a board just outside the specification read as just inside. With the margin, such a reading fails. A good board close to the end can then fail too.

## Guardband

`guardband_pct` stands in the limit, here in a [sequence](../sequences/sequences.md):

```yaml
# sequences/rail.yaml
steps:
  - name: rail_within_spec
    test: tests/test_rail.py::test_rail_within_spec
    limits:
      v_rail: {nominal: 3.3, tolerance_pct: 2, guardband_pct: 10, unit: V}
```

`v_rail` is the name under which the test measures the rail. `nominal` and `tolerance_pct` are a [tolerance](tolerances.md). A reading of 3.362 V is inside 3.3 V ± 2 %, but fails:

```text
v_rail = 3.362 V fails limit 3.2406 ≤ v_rail ≤ 3.3594 V
```

You can write a guardband in a sequence, a [profile](../profiles/profiles.md) or the marker `testerkit_limits`, but not in a `verify` call.

## Computed limit

With two ends, the percentage is of the distance between them, and half of it is taken from each end:

| | Calculation | Result |
|---|---|---|
| Tolerance | 3.3 V ± 2 % | 3.234 to 3.366 V |
| Distance | 3.366 V - 3.234 V | 0.132 V |
| Guardband | 10 % of 0.132 V | 0.0132 V |
| Each end | 0.0132 V / 2 | 0.0066 V |
| Limit | 3.234 V + 0.0066 V, 3.366 V - 0.0066 V | 3.2406 to 3.3594 V |

It is the same for `low` and `high`: `{low: 3.2, high: 3.4, guardband_pct: 10}` accepts 3.21 to 3.39. With a limit [from the part](spec-limits.md), the ends are computed first: `{characteristic: rail_3v3, tolerance_pct: 2, guardband_pct: 10}` gives the limit in the table when the part's value is 3.3 V.

With one end, the percentage is of the value of that end, without its sign. `comparator` doesn't have to be written:

| Limit | Accepts |
|---|---|
| `{high: 5, guardband_pct: 20}` | up to 4 |
| `{low: 3, guardband_pct: 10}` | from 3.3 |
| `{low: -5, guardband_pct: 20}` | from -4 |

The same 10 % can therefore move an end much further than in a limit with two ends. For `{nominal: 3.3, tolerance_pct: 2, guardband_pct: 10, comparator: LE}` the upper end is 3.0294 V, below the nominal value. Check the limit that `testerkit show` prints after the first run.

## Amount

`guardband_abs` is the margin as an amount, in the unit of the limit. Use it when you know the measurement uncertainty as a number, or when an end is 0, where a percentage gives no margin. The amount comes off each end whole:

| Limit | Accepts |
|---|---|
| `{high: 5, guardband_abs: 0.1}` | up to 4.9 |
| `{low: 3.2, high: 3.4, guardband_abs: 0.01}` | 3.21 to 3.39 |

It goes wherever `guardband_pct` goes, and one limit takes only one of the two.

## Refused margins

A negative margin, both margins on one limit, and a margin so large that the low end passes the high end are [refused](limits.md#refused-limits). Where the ends come from a tolerance with an amount, from the part or from a function, this is found at the reading, and the step is errored.

The saved measurement has the tightened limit, without the guardband or the ends before it.

## Guardband scope

A guardband belongs to one limit. There is none for a whole sequence or phase, because margins are sized per measurement.

A limit in a profile [replaces the whole limit](../configuration/setting-precedence.md#named-entries) of the sequence. State the guardband again there, or it is gone.

A guardband beside `bands` applies in every [band](bands.md), a limit for certain conditions. A band that states its own guardband uses that one instead.

## Uncertainty

You choose the margin, for example from the accuracy of the instrument in its range. [Measurement confidence](measurement-confidence.md) covers how much to trust a reading, and [Capabilities](../stations/capabilities.md) where an instrument's accuracy is described.

## Related pages

- [Tolerances](tolerances.md): the limit that a guardband tightens.
- [Measurement confidence](measurement-confidence.md): how much margin a measurement needs.
- [Capabilities](../stations/capabilities.md): the ranges and accuracy of an instrument.
