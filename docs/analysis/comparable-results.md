# Comparable results

Two readings are comparable when they are the same measurement, taken under the same conditions: for example the rail voltage `v_rail` of two boards, both at an input of 4.5 V.

TesterKit puts readings together by the names and values saved with them. If a name changes, one history becomes two. If a condition isn't recorded, readings taken under different conditions end up in one group, and their average describes neither.

## Two readings

A board was tested twice. These are the saved fields that say if the readings compare:

| Field | First run | Second run |
|---|---|---|
| Part number | PB-100 | PB-100 |
| Serial number | SN008 | SN008 |
| Step | `rail_across_input` | `rail_across_input` |
| Measurement | `v_rail` | `v_rail` |
| Input `vin` | 4.5 | 4.5 |
| Limit | 3.2 to 3.4 V | 3.2 to 3.4 V |
| Reading | 3.17 V, failed | 3.31 V, passed |

A [step](../sequences/steps.md) is one named part of a [run](../runs/runs.md), the results of testing one unit once. An [input](../tests/inputs-and-outputs.md) is a condition, such as `vin`.

Everything but the reading matches, so this is one board that failed and then passed. With `vin` at 5.5 in the second run, the readings wouldn't compare.

## Same unit

**A unit is its part number and serial number together.** SN008 of PB-100 and SN008 of PB-200 are two units in [metrics](metrics.md) and in a [diagnosis](diagnosis.md).

The exceptions are searches by serial number alone: `testerkit runs --uut-serial-number SN008` and the **UUT History** tab of a run list both boards. The tab looks only at the latest 100 runs. For the command, add `--uut-part-number`.

**Each run without a serial number counts as a unit of its own,** so a retest looks like a new board. The run also records [where the serial number came from](../runs/unit-identity.md#identity-in-results), such as the unit itself or your input.

## Same measurement

These must match:

- the path of the step
- without a sequence, the file that holds the test
- the name of the measurement
- the [characteristic](../parts/characteristics.md) of the part, the property that was measured, if there is one
- the pin of the unit, if there is one

**The part number isn't in this list.** If two products have the same step and measurement names, a diagnosis compares only the part number of its run, and `testerkit input-set-cells` prints a line for each. The [Measurements screen](explore-measurements.md) draws them together until you choose a part or group by it.

**Renaming a step or a measurement starts a new history.** The earlier readings stay under the old name, and nothing connects the two. Without a sequence, so does moving a test to another file.

In a [called sequence](../sequences/called-sequences.md), the path also holds the name of the call, such as `rail_checks/rail_within_spec`. The same test run directly is another measurement.

If you move the probe and keep all the names, TesterKit puts the old and new readings together.

## Same conditions

The conditions of a reading are the inputs saved with it: the values of a [sweep](../tests/sweeps.md), a list of values to repeat a test with, and those set with `context.configure`, the call that sets a condition in a test. All must match in name, value and unit.

- **`5` and `5.0` are two conditions.** Write a value the same way everywhere. The screens show both as `5`.
- **An output isn't a condition.** A temperature recorded with `context.observe`, the call that records a value, is saved, but doesn't keep readings apart.
- **A value saved for the whole run isn't a condition either,** such as a chamber number asked for as a [required input](../runs/required-inputs.md). Set it in the test with `context.configure` to make it one.
- **One pass of a test has one set of conditions.** If a test sets `load` to 0, reads, and then sets `load` to 1, the reading is saved with a load of 1. Use a sweep instead.

## Attempts and retests

| | What repeats | What is saved |
|---|---|---|
| [Retry](../tests/retries.md) | A step, or one pass of a sweep, that failed or errored | Another attempt in the same run |
| Retest | The whole test of the unit, started again | A new run |
| Sweep | A test, with other values | A vector, one pass of the test, for each set of values |

In a step with a sweep, only the last attempt of a vector is compared with other runs. The [Measurements screen](explore-measurements.md) can include the earlier ones.

**In a step without vectors, every attempt is compared.** A ripple reading that failed at 51.2 mV and passed at 32 mV on the retry counts as two readings.

## Changed limits

Each reading keeps the limit and the outcome it had when it was taken.

A limit isn't part of a measurement's identity. The Measurements screen draws readings with different limits separately, and a diagnosis lists them together. See [Change a limit](../limits/change-a-limit.md#old-results).

## Related pages

- [Explore measurements](explore-measurements.md): look at comparable readings side by side.
- [Unit identity](../runs/unit-identity.md): where the serial and part number come from.
- [Yield](yield.md): how retests count.
