# Yield and metrics

Is the line healthy, and can you report this number? The **Metrics** screen and `testerkit metrics` answer the first question. This page is mostly about the second: what each number counts, and what it leaves out.

> **Draft note, remove before publishing.** `summary`, `retest` and `pareto` for the ten boards were run on main `e48fa091`, 2026-12-23. The other numbers are from an earlier version, and nothing they come from has changed since.

## One example for the whole page

Ten boards, twelve runs. Each run takes two readings: `v_rail` (3.2 to 3.4 V) and `ripple` (50 mV or less).

- Eight boards passed the first time.
- **PB-03** failed on ripple, was tested again, and passed.
- **PB-07** failed on ripple twice.

```bash
testerkit metrics summary
```

```text
Period       Part     Runs  Pass  Fail    FPY  Final    RTY     DPMO     DPPM
2026-12-23   PB-100     12     9     3  80.0%  90.0%  75.0%   125000   250000
```

(Two columns are cut here: the station and the average time.) The **Yield** tab shows the same numbers for the whole period. The command gives one line for each part, station, phase and day.

## Which number do you need?

| Question | Number | In the example |
|---|---|---|
| How many boards are good the first time? | First-pass yield (FPY) | 8 of 10 boards = 80% |
| How many boards are good in the end? | Final yield | 9 of 10 boards = 90% |
| How many of my runs passed? | The yield trend | 9 of 12 runs = 75% |
| How likely is a board to get through every step without a miss? | Rolled yield (RTY) | 75% |
| How many readings are out of limits? | DPMO | 3 of 24 readings = 125,000 per million |
| How many runs fail? | DPPM | 3 of 12 runs with a verdict = 250,000 per million |

FPY and final yield count **units**. The others count runs, attempts or readings, so testing a bad board five more times makes them worse and leaves FPY alone. When somebody asks for "the yield", say which one you give.

## First-pass and final yield

> First-pass yield = units whose **first** run passed ÷ units with a verdict
>
> Final yield = units whose **latest** run passed ÷ units with a verdict

| Run | Counts? |
|---|---|
| passed, or failed | Yes |
| errored or stopped, and something had already failed | Yes, as a failure |
| errored or stopped, and nothing had failed | No. It says nothing about the unit. The number of such units is shown beside the yield |

**[A unit is](../fundamentals/what-makes-results-comparable.md#the-same-unit)** one serial number of one part number, in one phase. It's good when it [passed every sequence](../fundamentals/what-makes-results-comparable.md#one-passed-sequence-isnt-a-passed-unit) it ran. A retest on another bench is a retest, not a new first pass.

**[A retry isn't a retest](../fundamentals/what-makes-results-comparable.md#retry-retest-and-sweep).** A board that passes on a retry inside its first run is a first-pass success.

### The dates you choose can change it

"First" means the first run **inside the dates and filters you picked**. Take two boards: W1 failed ten days ago and passed today, W2 passed today.

| Dates | First-pass yield |
|---|---|
| All | 1 of 2 = 50% |
| Today only | 2 of 2 = 100%. W1's failure is out of sight |

So don't report the first-pass yield of a single day if units come back later. Take a period long enough to hold their first run, such as the whole lot.

## Rolled yield (RTY)

> RTY = the pass rates of all steps, multiplied

In the example, `test_rail` passed 12 of 12 times and `test_ripple` 9 of 12: 1.00 × 0.75 = 75%.

Every run and every attempt counts, so a retry lowers it. A step that never judges anything, such as switching on the supply, is left out. A step that always fails makes it 0%.

## DPMO and DPPM

> DPMO = failed readings ÷ all readings × 1,000,000
>
> DPPM = failed runs ÷ runs with a verdict × 1,000,000

In the example 3 of 24 readings failed: 125,000. And 3 of 12 runs with a verdict failed: 250,000.

**DPPM here counts runs, not parts.** Only one of the ten boards is bad in the end, which would be 100,000 defective parts per million. Don't put this number in a customer report as it is.

## Ppk: how much room is left

Yield tells you how many boards failed. Ppk tells you how close the good ones came. It compares the distance from the mean to the nearer limit with the spread of the readings:

> Ppk = (distance from the mean to the nearer limit) ÷ (3 × standard deviation)

```bash
testerkit metrics ppk
```

```text
Measurement                  N       Mean      Sigma     Ppk      Pp
ripple                      12    44.5833     9.3562   0.193     N/A
v_rail                      12     3.3000     0.0135   2.472   2.472
```

By hand, for `v_rail`: the mean is 3.3 V, and both limits are 0.1 V away. 0.1 ÷ (3 × 0.013484) = 2.47.

For `ripple`, only the high limit exists: (50 − 44.583) ÷ (3 × 9.356) = 0.19.

| Ppk | On screen | Meaning |
|---|---|---|
| 1.33 or more | green | The nearer limit is at least 4 standard deviations away |
| 1.00 to 1.33 | orange | Watch it |
| below 1.00 | red | Expect failures, even if you haven't seen any |

**Pp** is the same with the mean moved to the middle. If Pp is much better than Ppk, the readings are off-centre, not too spread out. It needs both limits.

**It is Ppk, not Cpk.** Cpk uses only the short-term spread, within a group of boards made together. Ppk uses the spread of everything you selected, drift and differences between lots included. TesterKit doesn't calculate Cpk. If a customer asks for it, [export the readings](export-results.md).

What is counted: every reading that was judged, also from a run that was stopped later. Readings with different limits, parts, stations or pins get a line each. Sweep conditions don't: a test at three loads gives one line for all three. Judge a swept test on the [Measurements](explore-measurements.md) screen, which keeps them apart. A line needs at least 10 readings; `--min-samples` changes that.

### When you can't trust a Ppk

Ppk speaks for boards you haven't measured, and TesterKit prints it whatever the readings look like. It takes three things for granted:

- **The process is stable.** If the readings drift from day to day, the next lot won't look like this one.
- **The spread is roughly normal,** a bell shape. Two groups of readings, such as from two suppliers, aren't.
- **There are enough boards.** With fewer than 30, treat Ppk as a hint. NIST asks for [about 50 independent values](https://www.itl.nist.gov/div898/handbook/pmc/section1/pmc16.htm).

**Ten readings of one board aren't ten boards.** They show [how well the meter repeats](../fundamentals/how-far-to-trust-a-result.md#is-the-meter-good-enough-for-this-limit), not how much the boards differ. Ppk counts them all the same, so keep such repeats in `development`.

**A guardband lowers Ppk.** Ppk uses the limit each reading was judged by, so with a [10% guardband](../build-tests/limits.md#allow-for-the-meters-error) the edges for `v_rail` are 3.21 and 3.39 V. The same readings then give 0.09 ÷ (3 × 0.013484) = 2.22, not 2.47. The boards didn't get worse.

## Where failures and time go

| Tab, command | What it counts | In the example |
|---|---|---|
| **Pareto**, `metrics pareto --group-by step` | Failed attempts of each step, most first. Also by part or by measurement | `test_ripple`: 3 of 12, 25% |
| **Retest**, `metrics retest` | Units that ran more than once | 2 of 10 = 20%. Extra runs per unit: 2 ÷ 10 = 0.2 |
| **Time loss**, `metrics time-loss` | Seconds spent in runs that passed, failed and errored | see below |
| **Assets** | How long each instrument was connected. No command yet | |

**The top step isn't always the cause.** One bad supply can fail every step after it. Open a failed run and look at its first failure.

**Time loss** counts every run. Four runs of 4 s (passed), 2 s (failed), 1 s (errored) and 3 s (errored) make 10 s in total: 4 s passed, 2 s failed, 4 s errored. A stopped run is in the total but in none of the three columns.

**To shorten a test,** open a normal run and sort its **Steps** tab by duration. Then look for waits longer than the hardware needs, and for a [sweep](../build-tests/sweeps.md) that sets the slowest condition more often than it has to.

**Assets** adds up the time from connecting to disconnecting. An instrument connected for 3.0 s in one session and 3.8 s in another shows 6.8 s and 2 sessions. The phase, part, station and lot filters don't apply to it.

## Before you report a number

- [ ] **Phase.** Totals never mix phases. If you choose none, `development` is left out as soon as there are runs of another phase. Choose `production` to be sure.
- [ ] **Serial numbers.** Boards that share one count as one unit, and each run without one counts as a unit of its own.
- [ ] **Dates.** Long enough to hold each unit's first run.
- [ ] **How many units.** 90% of 10 boards is one bad board. One more would make it 80%.
- [ ] **Units with no verdict.** If there are many, the bench is the problem, and the yield says little.

## Good to know

- **Days are the station's own.** A run counts on the day it started, by the clock where the bench is.
- **With `metrics summary`, a unit retested on another day is split.** Its first run counts on one line and its latest on another. Use the **Yield** tab for one number over the whole period.
- **Renaming a sequence starts a new count.** Every unit has a first run again.
- **Runs with no part number** are shown as `unknown`.
- **There are no alerts.** TesterKit doesn't tell you when yield drops. If you use [Grafana](../connect-other-tools/grafana.md), its own alert rules can.

From Python, `MeasurementsQuery` in the [Query API](../reference/data/query-api.md) gives the same numbers.

OPEN: Should DPPM count units, as its name says? If so, by their first run or their latest?

OPEN: Does Ppk use the attempts that a retry replaced? Today it does, and the Measurements screen doesn't. Y229 says "every judged reading", which can be read both ways.

OPEN: Should first-pass yield look for a unit's first run outside the chosen dates?

WAITS: metrics rules (Y229). Today an errored or stopped run counts against yield, and a run that ended before its first reading isn't counted anywhere, also not in Time loss. The program shows 7 s and 1 s errored for the four runs above, not 10 s and 4 s. The number of units with no verdict isn't shown. DPPM counts an errored run as a failed one, and divides by all runs. Ppk also counts a `measure` that has a limit.

WAITS: issue 76. Today a unit counts as good if it passed any one of its sequences.

WAITS: issue 77. Today a step that always fails is left out of RTY, which then looks perfect.

WAITS: issue 78. Whether a stopped run counts depends on when it was stopped.

WAITS: finding RES-5. Ppk also mixes steps that share a reading name. When both are fixed, conditions get a line each, and the sentence about swept tests goes.

WAITS: finding RES-6. Today Retest counts within one day and one station, so a board tested again the next day isn't a retest.

WAITS: finding RES-7. Today `--since` and `--until` of `metrics` count whole days, and with `--period week` or `month` they can drop the current one.

WAITS: finding RES-8. Today Assets shows about twice the connected time: 13.6 s for the two sessions above.
