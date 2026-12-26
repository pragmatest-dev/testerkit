# Asset utilization

Asset utilization is the time each instrument was connected to TesterKit, compared with the other instruments, for example a multimeter with half of the connected time of a bench.

It shows which instruments your tests connect, and for how long. It doesn't show whether an instrument was measuring: one that is connected and idle counts the same.

## Definition

For each connection, TesterKit saves when the instrument was connected and when it was disconnected. The connected time is the sum of these times.

**Today, the connected time is about twice the real one.** An instrument that is connected before the run starts is recorded a second time when the run starts, and the table adds both. **Share** is hardly affected, because it is the same for all instruments.

A row stands for one [role](../stations/roles.md), the instrument's name in the station file, at one address. **Sessions** is the number of [sessions](../data/sessions.md) in which it was connected. A session is one start of `pytest`, for instance. **Share** is the instrument's part of the connected time of all instruments in the table.

## Counted connections

This table counts connections, not [runs](../runs/runs.md). It includes sessions in every [phase](../profiles/phases.md) and with every outcome, also runs without a reading.

The filters for phase, part, station, lot and profile have no effect on this tab. **Since** leaves out connections made before that day, which starts at midnight UTC here.

**Until doesn't leave anything out.** It only ends the time of connections that have no saved end.

## Example

These are the 12 runs of ten boards from [Yield](yield.md#example), each started on its own. The **Assets** tab of the [Metrics screen](../operator-ui/metrics.md) shows:

| Role | Resource name | Sessions | Connected (s) | Share |
|---|---|---|---|---|
| dmm | SIM::DMM | 12 | 39.2 | 50.0% |
| psu | SIM::PSU | 12 | 39.2 | 50.0% |

By hand: the station has two instruments, both connected for the whole session. Each has 39.2 of 78.4 s, or 50%.

The real connected time is about half of 39.2 s, or 19.6 s. That is a little more than the [19.3 s](time-loss.md#example) that the 12 runs took, because instruments are connected before a run starts and disconnected after it ends.

## Interpretation

**A share of 50% isn't half of the day.** It only compares the instruments in the table with each other. Don't divide **Connected (s)** by the available hours: the result would be up to twice the real one.

**A session that was killed keeps counting.** Its instruments were never recorded as disconnected, so their time grows until now, or until midnight UTC at the start of the **Until** day. If one instrument has far more hours than sessions explain, look for [`aborted`](../runs/outcomes.md#early-endings) runs.

**The same role and address on two benches is one row.** With addresses such as `GPIB0::22::INSTR`, two benches that save to the same place can be added together. The table has no serial number.

## Screens and commands

Only the **Assets** tab of the Metrics screen adds up the times. There is no command, HTTP route or MCP tool for the sums. This lists the saved connections; the lines of two sessions are shown:

```text
$ testerkit events --event-type fixture.instrument_connected --role dmm --since 1h
occurred_at               event_type                    session_id                            run_id         role
------------------------  ----------------------------  ------------------------------------  -------------  ----
2026-12-26T00:22:39-0700  fixture.instrument_connected  756f328f-1dd6-4c31-af4e-3951757069e7                 dmm
2026-12-26T00:22:39-0700  fixture.instrument_connected  756f328f-1dd6-4c31-af4e-3951757069e7  9c8d5dd0-a610  dmm
2026-12-26T00:22:40-0700  fixture.instrument_connected  34d8b7ca-0b62-4d17-974d-c20540903aef                 dmm
2026-12-26T00:22:40-0700  fixture.instrument_connected  34d8b7ca-0b62-4d17-974d-c20540903aef  e57333a0-a26c  dmm
```

Each session has a second line with a run ID. The tab counts both. `fixture.instrument_disconnected` lists the ends.

## Related pages

- [Metric definitions](../reference/metric-definitions.md#time): the formula.
- [Read events](../data/read-events.md): the saved connections, one by one.
