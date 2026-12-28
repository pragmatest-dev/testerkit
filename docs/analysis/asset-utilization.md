# Asset utilization

Asset utilization is the time each instrument was connected to TesterKit, compared with the other instruments, for example a multimeter with half of the connected time of a bench.

It shows which instruments your tests connect, and for how long. It doesn't show whether an instrument was measuring: one that is connected and idle counts the same.

## Definition

For each connection, TesterKit saves when the instrument was connected and when it was disconnected. The connected time is the sum of these times.

A row stands for one [role](../stations/roles.md), the instrument's name in the station file, at one address. **Sessions** is the number of [sessions](../data/sessions.md) in which it was connected. A session is one start of `pytest`, for instance. **Share** is the instrument's part of the connected time of all instruments in the table.

## Counted connections

This table counts connections, not [runs](../runs/runs.md). It includes sessions in every [phase](../profiles/phases.md) and with every outcome, also runs without a reading.

The filters for phase, part, station, lot and profile have no effect on this tab. **Since** leaves out what was connected before that day. But if a later run of the same [session](../data/sessions.md) starts on or after that day while the instrument is still connected, the connection is counted from that run's start. **Until** leaves out connections made after that day, and a connection that is still open when the day ends counts up to then. On this tab both days are days in the time zone of the computer that runs `testerkit serve`.

## Example

A test with a multimeter and a supply takes about a second. It ran 12 times, each started on its own, with [mocks](../stations/mocks.md) for both instruments. The **Assets** tab of the [Metrics screen](../operator-ui/metrics.md) shows:

| Role | Resource name | Sessions | Connected (s) | Share |
|---|---|---|---|---|
| dmm | SIM::DMM | 12 | 13.2 | 50.0% |
| psu | SIM::PSU | 12 | 13.2 | 50.0% |

By hand: the station has two instruments, both connected for the whole session. Each has 13.2 of 26.4 s, or 50%.

13.2 s is a little more than the 13.0 s that the 12 runs took, because instruments are connected before a run starts and disconnected after it ends.

## Interpretation

**A share of 50% isn't half of the day.** It only compares the instruments in the table with each other. An instrument can be connected and idle, so **Connected (s)** divided by the available hours isn't how busy it was.

**A session that was killed keeps counting.** Its instruments were never recorded as disconnected, so their time grows until now, or until the end of the **Until** day. If one instrument has far more hours than sessions explain, look for [`aborted`](../runs/outcomes.md#early-endings) runs.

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

Each session has a second line with a run ID, for the same connection. The tab counts it once. `fixture.instrument_disconnected` lists the ends.

## Related pages

- [Metric definitions](../reference/metric-definitions.md#time): the formula.
- [Read events](../data/read-events.md): the saved connections, one by one.
