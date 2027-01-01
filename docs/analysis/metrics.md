# Metrics

A metric is a number calculated from many saved [runs](../runs/runs.md), such as the share of units that passed on their first run. A run is the results of testing one unit once.

TesterKit calculates it from the saved runs when you ask. For a single unit, start with [Failed units](failed-units.md).

## Available metrics

Ten boards of part PB-100 were tested in the [phase](../profiles/phases.md) `production`, the stage of testing they are in. Two were tested again. The readings were made without real instruments:

```bash
testerkit metrics yield --test-phase production
```

```text
Period       Part number Hostname      Station definition  Sequence  Runs  Pass  Fail    FPY  Final  Total Runs/unit    RTY     DPMO  Avg(s)
2026-12-30   PB-100      BENCH-PC-001  bench_01            board       12     9     2  80.0%  90.0%  75.0%      1.20  76.4%    58824     1.6
```

Some columns are left out or narrowed. `Total` is the total yield. `Hostname` is the network name of the computer that ran the test. `Station definition` is the name of the station file the run used, `—` without one. Every metric counts by both, so two station files on one computer have their own rows. The twelfth run [errored](../runs/outcomes.md), which has no column. These pages explain the others:

| Metric | Question | Command |
|---|---|---|
| [Yield](yield.md): FPY, Final, Total, RTY | How many units, or runs, pass? | `yield`, `trend` |
| [Defect rates](defect-rates.md): DPMO | How many readings fail? | `yield` |
| [Pareto](pareto.md) | What fails most? | `pareto` |
| [Process capability](process-capability.md): Ppk, Pp | How far are the readings from their limits? | `ppk` |
| [Retest rate](retest-rate.md) | How many units are tested again? | `retest` |
| [Time loss](time-loss.md): also Avg(s) | How much test time went to failed runs? | `time-loss` |
| [Asset utilization](asset-utilization.md) | How long is each instrument connected? | none, screen only |

## Filters

Every command takes these options. They compare with what the run saved, not with your files as they are now.

| Option | Selects |
|---|---|
| `--test-phase` | one phase, or `all` |
| `--uut-part-number` | the part number; `*` and `?` are wildcards |
| `--station-hostname` | the hostname, the network name of the computer that ran the test; `*` and `?` are wildcards |
| `--station-definition` | the name of the station file the run used; `*` and `?` are wildcards |
| `--uut-lot-number` | the lot, written exactly |
| `--profile-id` | the [profile](../profiles/profiles.md) the run used |
| `--sequence-id` | the [sequence](../sequences/sequences.md) the run ran; `(no sequence)` selects the runs without one |
| `--since`, `--until` | the runs that started from, and up to, a time |

Wildcards don't work in `pareto` by part or by step.

**`--since` and `--until` take a date, a date with a time, or how long ago,** such as `4h` or `7d`. Dates and times are read in this computer's time zone, or as UTC with `--utc`. A date alone in `--until`, such as `--until 2026-12-25`, includes the runs of that day. Both options select the same runs as in `testerkit runs`.

`--period` sets the length of time in one row of `yield`, `trend`, `retest` and `time-loss`: `day`, the default, `week` or `month`. A week starts on Monday. A row's day, week or month is that of the station's local date when the run started. A week or month that `--since` or `--until` cuts holds only the runs inside.

## Counted runs

A reading is one saved [measurement](../tests/measurements.md), for example from `verify` or `measure`, with or without a limit. A value or waveform saved with `observe` isn't one.

| Metric | Counts |
|---|---|
| Yield, retest rate | every [attempt](yield.md#definition), with or without readings |
| Time loss | runs that have ended, with or without readings |
| DPMO, Pareto by measurement | readings, also from runs that haven't ended |
| Ppk | readings of runs that have ended; one of each unit unless you choose [otherwise](process-capability.md#counted-runs) |
| Pareto by part and by step | runs that have ended, with or without readings; by part, those with a part number |

**A running or stopped run is not a yield [attempt](yield.md#definition).** Neither is a run in which nothing was checked, whose outcome is `done`.

## Phases

If you choose no phase, `development` runs are left out as soon as the data you selected has a run of another phase, also one without readings. Ppk and Pareto by measurement count only readings, so they leave `development` out only when another phase has a reading. If there are only `development` runs, they are counted.

So if PB-100 has production runs and PB-200 only development runs, PB-200 is missing until you select it alone or use `--test-phase all`.

**A [rehearsal](../profiles/rehearsals.md) is never counted,** whatever phase you choose. It is saved under the phase it rehearsed, marked as a rehearsal.

## Unit of counting

First-pass yield, final yield and the retest rate count units. Total yield and the yield trend count runs, DPMO readings. Ppk counts one reading of each unit unless you choose otherwise.

A unit is a part number and a serial number together. A run without a serial number is a unit of its own, so its retest looks like another unit. First-pass yield is then too high and the retest rate too low.

## Screens and commands

- **[Metrics screen](../operator-ui/metrics.md):** it opens with the last 30 days, while the commands use all days. Its Phase filter lists `all`, `development` and the phases found in the runs.
- **Command line:** `yield`, `trend`, `retest` and `time-loss` print a row for each part, hostname, station definition, phase and period; `yield` and `trend` also for each sequence. `--json` has the columns that the tables leave out.
- **[HTTP API](../reference/http-api.md):** `GET /api/metrics/yield` and the other command names. Here, in the MCP tool and on the screen, a date in `since` or `until` is the station's day, itself included.
- **[MCP tools](../reference/mcp-tools.md), for AI agents:** `testerkit_metrics`.

## Related pages

- [Metric definitions](../reference/metric-definitions.md): every formula in one place.
- [Check line health](check-line-health.md): the order to look at them in.
