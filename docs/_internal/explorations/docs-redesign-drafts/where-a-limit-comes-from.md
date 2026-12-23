# Where a limit comes from

You're writing the first production test for a power board. The datasheet promises 3.3 V ± 3%, so 3.201 to 3.399 V. Do you copy those two numbers into the test?

You can, and some boards that break the promise will pass. This page explains why, and where each number belongs.

> **Draft note, remove before publishing.** Run on `integrate/docs-check` (`f16d659a`), 2026-12-23. Outputs are trimmed to the lines that matter.

## The promise and the test

Two different things are easily called "the limit":

- **The spec** is what the product promises its user, under every condition the datasheet names. It changes when the [part](parts-stations-and-fixtures.md) changes.
- **The limit** is what this test accepts, at this bench, under the conditions of this test. You choose it. If you change it later, [old results stay as they were judged](what-makes-results-comparable.md#a-new-limit-doesnt-rejudge-old-results).

They differ because the test sees less than the promise covers. The datasheet promises 3.3 V ± 3% from −20 to 60 °C. Production measures once, at 25 °C. Say you know this from validation:

| What the test doesn't see | It can take |
|---|---|
| The rail moves between 25 °C and the extremes | 20 mV |
| The error of the meter and the wiring | 5 mV |

A board that reads 3.21 V at 25 °C meets the spec now, but may be at 3.19 V in the cold. So keep 25 mV clear at each end: accept 3.226 to 3.374 V.

In a sequence, a limit can take its numbers from the part's characteristic and pull them in with a [guardband](../build-tests/limits.md#allow-for-the-meters-error). The range is 198 mV wide. 25% of that, split between the two ends, takes about 25 mV off each:

```yaml
# sequences/power_board.yaml (in the step's settings)
    limits:
      output_voltage: {characteristic: output_voltage, guardband_pct: 25}
```

```text
output_voltage = 3.21 V fails limit 3.22575 ≤ output_voltage ≤ 3.37425 V
```

With the bare spec, the same board passed. If the spec changes, this limit follows it.

TesterKit does the arithmetic. How much margin the product needs is yours to work out, from measurements. In validation you measure at −20 and 60 °C, so there you need no margin for temperature. [How far to trust a result](how-far-to-trust-a-result.md) explains the meter's share.

## Nominal alone is not a limit

"It should be 3.3 V" is a target. It doesn't say whether 3.31 V is fine or 0.2 V is, so there's nothing to judge by. TesterKit refuses `{nominal: 3.3}` instead of guessing. Say [how far off is still good](../build-tests/limits.md#choose-how-to-say-it): a tolerance, or a lowest and a highest value. If you really mean exactly, as in a count of four LEDs, say that with `comparator: EQ`.

## A limit you don't have yet

Early on, nobody knows what a good input current is. Don't invent a wide limit to get a pass. It looks like a decision, and nobody comes back to it.

[Record the value](../build-tests/record-a-value.md) without judging it. `measure` does that, and so does `verify` without a limit in [`development`](phases.md#why-the-limit-rule-can-be-turned-off). Then measure enough boards, and [choose a limit from what you see](../analyze-results/explore-measurements.md#from-characterization-to-limits). Such a limit says "like the boards I measured". Only the spec says "good enough for the user", so check one against the other.

## Which file a number belongs in

Ask **what would make this number change?** Put it where that reason lives. Then one change means one edit, and no forgotten copy judges the next board.

| The number | Changes when | File |
|---|---|---|
| 3.3 V ± 3% | the design changes | [part](parts-stations-and-fixtures.md) |
| The output is on the meter's input 2 | the wiring changes | [fixture](../set-up-the-bench/fixtures-and-wiring.md) |
| The meter's address | the bench changes | [station](../set-up-the-bench/stations.md) |
| 25% guardband, 1 A load | you change how this product is tested | [sequence](../build-tests/sequences.md) |
| 3.25 to 3.35 V for one customer | that purpose changes | [profile](../build-tests/profiles.md) |
| Average 10 readings | the way to measure changes | the [test](../build-tests/write-a-test.md) |

If a number is in two of them, [Where a setting comes from](where-a-setting-comes-from.md) says which one counts.

## Condition names must match exactly

A spec or a limit may hold only under some condition, such as a `temperature` from −20 to 60. The test has to supply a condition with that very name. This one sweeps `temp`:

```text
characteristic 'output_voltage' of part 'power_board' has no spec band at temp=25
```

It looks like a hole in the spec, but it's a difference in spelling. TesterKit doesn't guess that `temp` means `temperature`, because a wrong guess would judge the board by the wrong limit. The step is errored, not passed.

The two names are often written by two people, the designer and the test engineer. Agree on them early, and copy them. [Limits that change with conditions](../build-tests/limits-that-change-with-conditions.md) shows how to write such a limit.

WAITS: how a part file writes its values (lowest, typical, highest). It's undecided, so this page shows no part file. Also, today a part with a second, general value doesn't report the wrong name: with ±10% as the general value, 3.5 V passed (issue 91).

WAITS: phases. In releases so far, `verify` without a limit is errored in `development` too.

WAITS: the limits rule (Y230). Today `{nominal: 3.3}` in a file means exactly 3.3 V, and inside `verify` it passes any reading: 0.2 V passed.
