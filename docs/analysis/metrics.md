# Metrics

A metric is a number calculated from many saved [runs](../runs/runs.md), such as the share of units that passed on their first run. A run is the results of testing one unit once.

TesterKit calculates it from the saved runs when you ask. For a single unit, start with [Failed units](failed-units.md).

## Available metrics

Ten boards of part PB-100 were tested in the [phase](../profiles/phases.md) `production`, the stage of testing they are in. Two were tested again. The readings were made without real instruments:

```bash
testerkit metrics summary --test-phase production
```

```text
Period       Part     Station       Runs  Pass  Fail    FPY  Final    RTY     DPMO     DPPM  Avg(s)
---------------------------------------------------------------------------------------------------
2026-12-25   PB-100   BENCH-PC-001    12     9     2  80.0%  90.0%  76.4%    58824   250000     1.6
```

The columns are narrowed. `Station` is the name of the computer, not the one in the station file, which `testerkit runs` shows. The twelfth run [errored](../runs/outcomes.md), which has no column. These pages explain the others:

| Metric | Question | Command |
|---|---|---|
| [Yield](yield.md): FPY, Final, RTY | How many units, or runs, pass? | `summary`, `trend` |
| [Defect rates](defect-rates.md): DPMO, DPPM | How many readings and runs fail? | `summary` |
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
| `--station-hostname` | the name of the station's computer; `*` and `?` are wildcards |
| `--uut-lot-number` | the lot, written exactly |
| `--profile-id` | the [profile](../profiles/profiles.md) the run used |
| `--since`, `--until` | the runs that started from, and up to, a time |

Wildcards don't work in `pareto` by part or by step.

**`--since` and `--until` take a date, a date with a time, or how long ago,** such as `4h` or `7d`. Dates and times are read in this computer's time zone, or as UTC with `--utc`. They select the same runs as in `testerkit runs`, with one exception: `--until 2026-12-25`, a date alone, includes the runs of that day. `testerkit runs` leaves them out.

`--period` sets the length of time in one row of `summary`, `trend`, `retest` and `time-loss`: `day`, the default, `week` or `month`. A week starts on Monday. A row's day, week or month is that of the station's local date when the run started. A week or month that `--since` or `--until` cuts holds only the runs inside.

## Counted runs

A reading is one saved [measurement](../tests/measurements.md), for example from `verify` or `measure`, with or without a limit. A value or waveform saved with `observe` isn't one.

| Metric | Counts |
|---|---|
| Yield, DPPM, retest rate | runs with at least one reading, also those that haven't ended |
| Time loss | runs with at least one reading that have ended |
| DPMO, Ppk, Pareto by measurement | readings, also from runs that haven't ended |
| Pareto by part and by step | runs that have ended, with or without readings; by part, those with a part number |

**A run without a reading is missing from yield.** A run that errors or is stopped before its first reading isn't counted, so yield can be higher than the line's. After a failed `assert`, the run normally goes on, so later steps can still save readings. [Check line health](check-line-health.md#excluded-runs) shows how to find such runs.

**In yield, a running or stopped run counts as not passed.** So does a run in which nothing was checked, whose outcome is `done`.

## Phases

If you choose no phase, `development` runs are left out as soon as the data you selected has a reading from another phase. If there are only `development` runs, they are counted.

So if PB-100 has production runs and PB-200 only development runs, PB-200 is missing until you select it alone or use `--test-phase all`.

**A [rehearsal](../profiles/rehearsals.md) is never counted,** whatever phase you choose. It is saved under the phase it rehearsed, marked as a rehearsal.

## Unit of counting

First-pass yield, final yield and the retest rate count units. DPPM and the yield trend count runs, DPMO and Ppk readings.

A unit is a part number and a serial number together. A run without a serial number is a unit of its own, so its retest looks like another unit. First-pass yield is then too high and the retest rate too low.

## Screens and commands

- **[Metrics screen](../operator-ui/metrics.md):** it opens with the last 30 days, while the commands use all days. Its Phase filter lists only `all`, `development`, `validation`, `characterization` and `production`. For another phase, use the command.
- **Command line:** `summary`, `trend`, `retest` and `time-loss` print a row for each part, station, phase and period. `--json` has the columns that the tables leave out.
- **[HTTP API](../reference/http-api.md):** `GET /api/metrics/summary` and the other command names. Here, in the MCP tool and on the screen, a date in `since` or `until` is the station's day, itself included.
- **[MCP tools](../reference/mcp-tools.md), for AI agents:** `testerkit_metrics`.

## Related pages

- [Metric definitions](../reference/metric-definitions.md): every formula in one place.
- [Check line health](check-line-health.md): the order to look at them in.
