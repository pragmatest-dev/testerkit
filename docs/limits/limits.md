# Limits

A limit is what a reading is compared with to decide whether it passes, such as 3.2 to 3.4 V for a 3.3 V supply rail.

With a limit, a board whose reading is outside it fails the test. Every limit has the same form wherever it is written, and the saved result uses the same words. When you only want to collect readings, such as while characterizing boards, you might not need one.

## Limit

This [sequence](../sequences/sequences.md), a file that lists the tests to run, has one limit. It is shortened from the [`04-sequence` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/04-sequence):

```yaml
# sequences/rail.yaml
steps:
  - name: rail_within_spec
    test: tests/test_rail.py::test_rail_within_spec
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}
```

- `v_rail` is the name of the [measurement](../tests/measurements.md). The test takes the reading with `verify("v_rail", ...)`, and TesterKit's `verify` finds the limit by that name.
- `low` and `high` are the ends.
- `unit` is the unit of the ends and is saved with the reading. A reading in a unit that differs only in the prefix is judged with the limit converted to it. See [Units](units.md).

An [unknown unit](units.md) in a sequence or a profile, such as `Vv`, stops the run before the first test.

## Limit forms

| Limit | Passes |
|---|---|
| `{low: 3.2, high: 3.4}` | from 3.2 to 3.4 |
| `{high: 0.3}` | 0.3 and below, also negative readings |
| `{nominal: 3.3, tolerance_pct: 2}` | within 2 % of 3.3, a [tolerance](tolerances.md) |
| `{nominal: 3, comparator: EQ}` | exactly 3; the [comparator](comparators.md) is the rule for comparing |

Next to `low` or `high`, `nominal` is only saved, unless the comparator is `EQ` or `NE`.

`min` and `max` are errors that name the right word:

```text
'max' is not a limit key. Did you mean 'high'?
```

**A limit that cannot judge anything is an error.** This holds for an empty limit, a limit with only a unit, a number as `nominal` alone, and `EQ` or `NE` without a `nominal`. A file or a marker is refused before the first test, and `testerkit validate` reports the files. A limit in the `verify` call errors the test when the line runs:

```text
the limit of verify('v_rail', ...) states only `nominal`, which does not say how to judge the value
  Fix: write `low` / `high`, or add `comparator: EQ` (or `NE`)
```

In a `verify` call, `characteristic` is only a label. A limit that names nothing else has nothing to compare with.

## Boundary values

Both ends are inside the limit. With `{low: 3.2, high: 3.4, unit: V}`:

| Reading | Outcome |
|---|---|
| 3.20 V | passed |
| 3.31 V | passed |
| 3.41 V | failed |

The failure shows both:

```text
v_rail = 3.41 V fails limit 3.2 ≤ v_rail ≤ 3.4 V
```

A [comparator](comparators.md) can leave an end out.

## Limit locations

You can write a limit in these places:

- **In the `verify` call,** as `limit=`, the default where no sequence or profile sets one. It takes `low`, `high`, `nominal`, `comparator` and `unit`, but no tolerance, [guardband](guardbands.md) or bands.
- **On the test,** with the [marker](../configuration/settings-on-a-test.md#marker-form) `testerkit_limits`, a line above a test function or class.
- **On a step** of a sequence, as above.
- **At the top of a sequence,** for each of its steps with a measurement of that name.
- **In a [profile](../profiles/profiles.md),** which holds settings for one situation, such as production.
- **In the [part](../parts/parts.md),** the product's specification. See [Spec limits](spec-limits.md).
- **In a [prompt](../tests/prompts.md),** for the operator's answer.

[Set a limit](set-a-limit.md) shows the call, the marker, the sequence and the profile. If several places have one, a single limit applies, whole; [Setting precedence](../configuration/setting-precedence.md) has the order.

## Refused limits

A limit that can never be right stops the run before the test that has it, and [`testerkit validate`](../configuration/validation.md) reports it for the files it reads. The message names the file or test, the measurement and the key:

| Refused | Key named |
|---|---|
| `low` above `high` (equal ends are allowed) | `low` |
| a negative [`tolerance_pct` or `tolerance_abs`](tolerances.md) | that key |
| both tolerances together | `tolerance_abs` |
| `guardband_pct` below 0 | `guardband_pct` |
| `guardband_pct` above 100 on a limit with two ends | `guardband_pct` |
| `guardband_abs` below 0 | `guardband_abs` |
| `guardband_abs` of more than half the distance between two ends | `guardband_abs` |
| both margins together | `guardband_abs` |

```text
sequences/rail.yaml: steps.a.limits.v_rail.low: `low` (3.4) is above `high` (3.2)
  Fix: swap them, or correct the one that is wrong
```

This holds in a marker, a sequence, a profile and a [band](bands.md). A value read with `{param: name}` is checked once it is read. `testerkit validate` reads a test's markers when a sequence uses the test. A `limit=` in a `verify` call and the bands of a part file are not checked for these.

## Unjudged readings

**No limit.** When `verify` finds no limit for the name, the [phase](../profiles/phases.md), the stage of testing the product is in, decides, so the test code stays the same for a phase that has no limits yet. In `development`, the default, the reading is saved as `done`, with a warning. A phase that [requires limits](../profiles/policies.md) stops the test with an error. A link to a band of the part that states only `typical`, or `nominal` without `accuracy`, [is no limit too](spec-limits.md#computed-limit).

**`null`.** `null` under `limits` means "record this reading and don't judge it", in every phase. It removes a limit stated elsewhere, also the [part's](spec-limits.md):

```yaml
# profiles/open.yaml
sequence: rail   # sequences/rail.yaml
steps:
  rail_within_spec:
    limits:
      v_rail: null
```

```text
Measurements:
  v_rail: 3.31 [done]
```

No limit has to be there to remove. `null` also works when only the step states one, as in the first example, at the top of a sequence, and in the [marker](../configuration/settings-on-a-test.md#marker-form) `testerkit_limits(v_rail=None)`. `null` in a sequence or a profile also removes a limit in the `verify` call. The marker's `testerkit_limits(v_rail=None)` doesn't.

## Saved limit

Each judged measurement is saved with the limit that judged it. `testerkit show` prints it:

```text
Measurements:
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4
```

A tolerance or guardband is saved as the ends it gave. For readings judged by an old limit, see [Change a limit](change-a-limit.md#old-results).

## Related pages

- [Set a limit](set-a-limit.md): the same limit in the test, a sequence and a profile.
- [Comparators](comparators.md): one-sided and exact limits.
- [Bands](bands.md): limits that depend on conditions.
