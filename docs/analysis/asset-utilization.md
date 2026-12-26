# Asset utilization

Asset utilization is the time each instrument was connected to TesterKit, for example a multimeter that was connected for 39.2 s in 12 sessions.

It shows which instruments your tests connect, and for how long. It doesn't show whether an instrument was measuring: one that is connected and idle counts the same.

## Definition

For each connection, TesterKit saves when the instrument was connected and when it was disconnected. The connected time is the sum of these times.

A row stands for one [role](../stations/roles.md), the instrument's name in the station file, at one address. **Sessions** is the number of [sessions](../data/sessions.md) in which it was connected. A session is one start of `pytest`, for instance. **Share** is the instrument's part of the connected time of all instruments in the table.

## Counted runs

This table counts connections, not [runs](../runs/runs.md). It includes sessions in every [phase](../profiles/phases.md) and with every outcome, also runs without a reading.

The filters for phase, part, station, lot and profile have no effect on this tab. **Since** leaves out connections made before that day, which starts at midnight UTC here.

**Until doesn't leave anything out.** It only ends the time of connections that have no saved end.

## Example

These are the 12 runs of ten boards from [Yield](yield.md#example), each started on its own. The **Assets** tab of the [Metrics screen](../operator-ui/metrics.md) shows:

| Role | Resource name | Sessions | Connected (s) | Share |
|---|---|---|---|---|
| dmm | SIM::DMM | 12 | 39.2 | 50.0% |
| psu | SIM::PSU | 12 | 39.2 | 50.0% |

By hand: the station has two instruments, both connected for the whole session. Each has 39.2 of 78.4 s, or 50%. For one session that is 39.2 / 12 = 3.3 s.

The 12 runs took [19.3 s](time-loss.md#example) together. The instruments were connected for longer, because they are connected before a run starts and disconnected after it ends.

## Reading the number

**A share of 50% isn't half of the day.** It only compares the instruments in the table with each other. For the use of a bench, divide the connected time by the hours you had it.

**A session that was killed keeps counting.** Its instruments were never recorded as disconnected, so their time grows until now, or until midnight UTC at the start of the **Until** day. If one instrument has far more hours than sessions explain, look for [`aborted`](../runs/outcomes.md#early-endings) runs.

**The same role and address on two benches is one row.** With addresses such as `GPIB0::22::INSTR`, two benches that save to the same place can be added together. The table has no serial number.

## Surfaces

Only the **Assets** tab of the Metrics screen shows this. There is no command, HTTP route or MCP tool for it.

## Related pages

- [Metric definitions](../reference/metric-definitions.md#time): the formula.
- [Read events](../data/read-events.md): the saved connections, one by one.
