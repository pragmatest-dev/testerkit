# What makes results comparable

The power board's 3.3 V rail read 3.17 V this morning and failed. An hour later it read 3.31 V and passed. Did a board get better, or are these two boards? Did the rail move, or was the load different?

A yield or a trend is only right if it puts the right results together. TesterKit does that by a few names and numbers you give it. This page says which, and what goes wrong when they change.

> **Draft note, remove before publishing.** Run on `f16d659a`, and the yields again on main `4cdfcd39`, 2026-12-23. Outputs are trimmed to the columns that matter.

## The same unit

A unit is a **part number and a serial number together**. Here are the two runs above, first with `--uut-serial PB-0040` on both and then with no serial number:

| | Runs | First-pass yield | Final yield | What TesterKit sees |
|---|---|---|---|---|
| With the serial number | 2 | 0% | 100% | One board, which failed and then passed |
| Without | 2 | 50% | 50% | Two boards, one bad and one good |

The readings are the same. Without a serial number TesterKit can't know that a run is a retest, and it doesn't guess: **each run without one is a unit of its own.** So a retest looks like a new board that passed the first time. That's why every [phase](phases.md) but `development` asks for one, unless you turn the rule off.

The part number counts because two products may use the same serial numbers. Serial 0040 of PB-100 and serial 0040 of PB-200 are two units. Phases are kept apart too: a pass in `validation` doesn't change a unit's yield in `production`.

Two more names decide which results are counted together. A sequence goes by its file name, so renaming the file gives every unit a first run again. The yield tables call a bench by the PC's hostname, not by the name of its station file. [Yield and metrics](../analyze-results/yield-and-metrics.md#first-pass-and-final-yield) shows what is counted.

A mistyped number gives this board another board's history. [Several products on one bench](../run-and-operate/several-products-on-one-bench.md#what-testerkit-checks) shows what can be checked.

## The same measurement

Two readings are the same measurement when four things match: the **step**, the measurement's **name**, and, if you use them, the **characteristic** of the part and the **pin**.

These names are the identity, and that has two consequences:

- **A rename starts a new history.** Change `v_rail` to `rail_3v3` and the trend begins today. The old readings are still there, under the old name.
- **An old name on a new thing mixes two histories.** Suppose you move the probe from the connector to the regulator and keep the name. The trend then jumps, and it looks as if the boards changed.

So keep a name as long as it means the same thing, and change it when the meaning changes. [Record a value](../build-tests/record-a-value.md#name-it-for-the-person-reading-the-results) helps you choose one.

## The same conditions

3.31 V with no load and 3.17 V at 1 A isn't drift. It's one rail under two conditions, and an average of the two describes neither.

TesterKit keeps readings apart by their inputs: the values of a [sweep](../build-tests/sweeps.md), and what you write down with `context.configure`. It can't separate what it wasn't told. If the load is set by hand and never recorded, both readings land in one group, with a spread nobody can explain. Ask of each test: what would change this reading, and is it recorded? The time of day may be one answer: a bench that is cold at eight reads differently at noon.

An answer given [before the run](../run-and-operate/production-runs.md#ask-for-more-than-a-serial-number), such as the room temperature, is saved with the run but doesn't keep readings apart. If only readings at the same temperature should be compared, record it in the test with `context.configure`.

**A vector has one set of conditions.** Set `load` to 0 A, read, set it to 1 A and read again, all in one test, and both readings are saved at 1 A. Use a sweep, or two tests.

## One passed sequence isn't a passed unit

Board PB-0070 fails the `functional` sequence, then passes `burn_in`. It isn't a good board: burn-in never checked what failed.

So each [sequence](../build-tests/sequences.md#one-sequence-or-several) keeps its own first and latest result for a unit, and a unit is good when it passed every sequence it ran. A pass in one never hides a failure in another.

TesterKit doesn't know which sequences your product needs. A board that never saw `functional` has no failure there, and nothing tells you it's missing. Check that before you ship.

## Retry, retest and sweep

All three run a test more than once, for three different reasons:

| | What repeats | Why | What you get |
|---|---|---|---|
| **[Retry](../build-tests/retries.md)** | A step or vector, inside one run | It failed or errored, and your rule allows another try | One run. The last attempt decides it |
| **[Retest](../run-and-operate/when-a-unit-fails.md#test-it-again)** | The unit, in a new run | A person decided to test it again | Two runs. The first counts in first-pass yield, the latest in final yield |
| **[Sweep](../build-tests/sweeps.md)** | A test, at other conditions | You want to know them all | One run. Every vector has to pass |

The difference shows in the numbers. A board rescued by a retry is a first-pass success. One rescued by a retest isn't. And a sweep over five loads isn't five tries: one bad load fails the board.

## A new limit doesn't rejudge old results

A board read 3.21 V last month and passed, because the [limit](where-a-limit-comes-from.md) was 3.2 to 3.4 V. Today you raise the lower limit to 3.25 V. **Last month's board stays passed.** Each reading keeps the limit it was judged by, so the record shows what you knew and decided then.

A yield that spans the change therefore mixes two rules: a drop may be your new limit, not worse boards. The [Measurements](../analyze-results/explore-measurements.md) screen keeps readings with different limits apart. The values are all saved, so you can still [look for shipped boards](../run-and-operate/traceability.md#one-serial-number) that read below 3.25 V. TesterKit won't do that by itself.

WAITS: issue 76. Today a unit counts as good if it passed any one of its sequences: PB-0070 counted as good in both yields when this was run.

WAITS: finding RES-5. Today Ppk in the metrics mixes conditions, and steps that share a measurement name. The Measurements screen doesn't.
