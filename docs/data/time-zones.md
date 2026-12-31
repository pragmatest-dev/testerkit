# Time zones

TesterKit saves times in UTC, the world's reference time, and shows it in the local time of whoever is looking. A run that started at 20:41 in Denver is saved as 03:41 UTC on the next day.

Runs from benches in different time zones can therefore be put in the right order, also across a change to daylight saving time.

## Stored time

This is one run, listed on a computer in Denver:

```bash
testerkit runs
```

```text
Run ID         Started                    UUT Serial      Project
a05bddaa-bfaa  2026-12-25T20:41:19-0700   SN001           power-board
```

With `--utc`, the command shows the time as it is saved. The `Z` at the end means UTC:

```text
Run ID         Started                    UUT Serial      Project
a05bddaa-bfaa  2026-12-26T03:41:19Z       SN001           power-board
```

The last columns are left out here. The folders and file names in the [data directory](data-directory.md) use UTC too: this run is in the folder `2026-12-26`, although it was still December 25 in Denver.

## Shown time

| Where you look | Time zone |
|---|---|
| `testerkit runs` and `testerkit show` | the computer where you type the command, with the offset from UTC, such as `-0700` |
| the same commands with `--utc` | UTC |
| the [operator UI](../operator-ui/results.md) | the computer where the browser runs |
| a [report](../analysis/reports.md) made with `testerkit show -f` | the computer that makes it, or UTC with `--utc` |

In Berlin, the same run is listed as `2026-12-26T04:41:19+0100`. Both times are the same moment.

To always get UTC, set the environment variable `TESTERKIT_UTC=1`. A date you give to `--since` or `--until` is read in local time, or in UTC with `--utc`. A date in `--until` includes that whole day. `--since 2026-12-26` does not find this run on the computer in Denver. With `--utc` it does.

`testerkit runs --json` writes local times with their offset, also with `--utc`. In the operator UI, the names of [sessions](sessions.md) and the times on a channel's charts are in the time zone of your browser. On the first screen a new browser opens, they can be in the time zone of the computer that runs `testerkit serve`; reload the screen.

## Station days

A station day is the calendar date at the [station](../stations/stations.md) when a run started. [Metrics](../analysis/metrics.md) such as the yield per day use it. A day's figures are therefore the same for everybody who looks at them.

**The Assets tab of the [Metrics screen](../operator-ui/metrics.md#filters) is different.** Its **Since** and **Until** are days in the time zone of the computer that runs `testerkit serve`.

Each run saves the station's offset from UTC when it starts. TesterKit takes the offset from the computer that runs the test. If that computer is not set to the time zone of the bench, for example because it is set to UTC, name the zone in the station file:

```yaml
# stations/bench_01.yaml
name: Bench 01
timezone: America/Los_Angeles
```

A run started at the same moment with this file has the station day December 25:

```text
Period          Total  Passed   Yield
--------------------------------------
2026-12-25          1       1  100.0%
```

This is the output of `testerkit metrics trend --period day`, without its `Sequence` column. In the charts, the axis names the zone: `Day (station time, America/Los_Angeles)`.

Write the zone as region and city, as in the [list of time zones](https://en.wikipedia.org/wiki/List_of_tz_database_time_zones). Daylight saving time is then handled for you. An unknown name stops `pytest` before the first test (path shortened):

```text
ERROR: stations/bench_01.yaml: timezone: Value error, timezone 'Los Angeles' is not a known IANA zone name
```

A change of `timezone` applies to new runs. Saved runs keep the offset they were saved with.

## Wrong clock

TesterKit takes the time from the clock of the test computer and doesn't check it. If the clock is an hour slow, the run is saved an hour too early. It then has the wrong place in lists, which are sorted by start time, and can be counted on the wrong day. Saved times are not corrected later. Let the operating system set the clock from a time server.

If the clock is right and only the time zone of the computer is wrong, the saved UTC time is right. The shown times and the station day are wrong. `timezone` in the station file gives new runs the right station day. Runs already saved keep the wrong one. If the clock was set by hand to show the right local time in the wrong zone, the saved time is wrong too.

## Related pages

- [Stations](../stations/stations.md): what else a station file contains.
- [Metrics](../analysis/metrics.md): the figures that are grouped by day.
- [Data model](data-model.md): what a run contains.
