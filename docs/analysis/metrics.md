# Metrics

A metric is a number calculated from many saved [runs](../runs/runs.md), such as the share of units that passed on their first run. A run is the results of testing one unit once.

One run tells you about one unit, a metric about a lot, a station or a week. TesterKit calculates it from the saved runs when you ask, so there is nothing to set up. For a single unit, start with [Failed units](failed-units.md).

## Metrics

Ten boards of part PB-100 were tested in the [phase](../profiles/phases.md) `production`, the stage of testing they are in. Two were tested again. The readings come from simulated instruments:

```bash
testerkit metrics summary --test-phase production
```

```text
Period       Part     Station       Runs  Pass  Fail    FPY  Final    RTY     DPMO     DPPM  Avg(s)
---------------------------------------------------------------------------------------------------
2026-12-25   PB-100   BENCH-PC-001    12     9     2  80.0%  90.0%  76.4%    58824   250000     1.6
```

The columns are narrowed. The twelfth run [errored](../runs/outcomes.md), which has no column. These pages explain the others:

| Metric | Question | Command |
|---|---|---|
| [Yield](yield.md): FPY, Final, RTY | How many units pass? | `summary`, `trend` |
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
| `--station-hostname` | the name of the station's computer, not of its station file; `*` and `?` are wildcards |
| `--uut-lot-number` | the lot, written exactly |
| `--profile-id` | the [profile](../profiles/profiles.md) the run used |
| `--since`, `--until` | the days on which runs started, both included |

Wildcards don't work in `pareto` by part or by step.

`--period day`, `week` or `month` sets the length of time in one row of `summary`, `trend`, `retest` and `time-loss`. A week starts on Monday.

**Only whole days are compared.** The day is the station's local date when the run started. `--since 4h` therefore doesn't mean the last four hours.

**Add `--utc` when you give a date.** The date is then used as you typed it. Without it, the date is first converted from your time zone to UTC, and in a zone east of UTC the range starts and ends a day early.

## Counted runs

| Metric | Counts |
|---|---|
| Yield, DPPM, retest rate | runs with at least one reading, also those that haven't ended |
| Time loss | runs with at least one reading that have ended |
| DPMO, Ppk, Pareto by measurement | readings, also from runs that haven't ended |
| Pareto by part and by step | all runs that have ended, with or without readings |

**A run without a reading is missing from yield.** If an instrument fails before the first reading, the run is errored, but yield doesn't show it. [Check line health](check-line-health.md#excluded-runs) shows how to find such runs.

**In yield, a running or stopped run counts as not passed.**

## Phases

If you choose no phase, `development` runs are left out as soon as the data you selected has a reading from another phase. If there are only `development` runs, they are counted.

So if PB-100 has production runs and PB-200 only development runs, PB-200 is missing until you select it alone or use `--test-phase all`.

## Unit of counting

First-pass yield, final yield and the retest rate count units. DPPM and the yield trend count runs, DPMO and Ppk readings. Their numbers therefore differ for the same runs.

A unit is a part number and a serial number together. A run without a serial number is a unit of its own, so its retest looks like another unit.

## Surfaces

- **[Metrics screen](../operator-ui/metrics.md):** it opens with the last 30 days, while the commands use all days. Its Phase filter lists only `development`, `validation`, `characterization` and `production`. For another phase, use the command.
- **Command line:** `summary`, `trend`, `retest` and `time-loss` print a row for each part, station, phase and period. The tables leave some of these out; `--json` has them.
- **[HTTP API](../reference/http-api.md):** `GET /api/metrics/summary` and the other command names.
- **[MCP tools](../reference/mcp-tools.md), for AI agents:** `testerkit_metrics`.

## Related pages

- [Metric definitions](../reference/metric-definitions.md): every formula in one place.
- [Check line health](check-line-health.md): the order to look at them in.
- [Comparable results](comparable-results.md): which readings belong together.
