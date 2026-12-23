# Sessions and runs

A **run** is one unit tested once. A **session** is one stretch of work with the bench, from when TesterKit starts until it lets go. Most of the time you only need runs. Sessions matter when you test several units at once, or use the bench without testing a unit.

> **Draft note, remove before publishing.** Checked against main `87c5dabd` (TesterKit 0.7.2), run 2026-12-23. Outputs are trimmed to the lines that matter.

| You do this | Sessions | Runs |
|---|---|---|
| Start `pytest` once | 1 | 1 |
| Start `pytest` again on the same unit | 1 more | 1 more |
| Start `pytest` with a fixture for two units | 1 | 2, one per unit |
| Read an instrument from a script with `connect()` | 1 | 0 |

## One start, one session

Each time you start `pytest` there is one new session, with one run in it. Testing the same unit again is a new session too. To find all the runs of a unit, look for [its serial number](what-makes-results-comparable.md#the-same-unit), not its session. [Traceability](../run-and-operate/traceability.md#one-serial-number) shows how.

## Test several units at once

If your [fixture](parts-stations-and-fixtures.md) holds two boards, one start of `pytest` makes one session and two runs. Each position is a **site**, and each board gets a run with its own serial number and outcome:

```text
Run ID         UUT Serial   Station      Outcome
30bff5d5-c64c  SN2          bench_dual   passed
b7c276fe-6118  SN1          bench_dual   passed
```

See [Test several units at once](../build-tests/several-units.md#describe-the-sites).

## Use the bench without testing a unit

To look at something quickly, connect from a script or a notebook:

```python
# look.py
from testerkit import connect

with connect("bench_1") as station:
    psu = station.instrument("psu")
    dmm = station.instrument("dmm")
    psu.set_voltage(5.0)
    print(dmm.measure_dc_voltage())
```

This is a session without a run. The instruments are the same as in a test, and the readings are saved, but there is no unit, no outcome and nothing in `testerkit runs`. When it matters whether the unit passed, write a test.

Leaving the `with` block ends the session and disconnects the instruments.

## Good to know

- **Always type the serial numbers, or have them scanned.** Don't put `--uut-serials` in `addopts` in your pytest settings. The numbers you gave are then lost.
- **Without serial numbers, you can't tell the two units apart afterwards.** `development` lets you leave them out. Other [phases](phases.md) ask for one per site.
- **pytest uses "session" too,** for `scope="session"` fixtures. That means one start of pytest, which here is the same thing. With several sites, each site has its own.
- **Two people, two sessions.** If they need the same instrument at the same moment, [one waits](../set-up-the-bench/shared-instruments-and-switching.md#how-long-an-instrument-is-kept).

## Open

- WAITS: phases. An unknown serial number will stay empty. Today both units are saved as `UUT001`.
- OPEN: `testerkit export` also takes a session's ID, but with two units it writes both readings into one file, under one unit's serial number. Left out of this page until that's fixed; export each run by its own ID. See the findings.

## Next

[What makes results comparable](what-makes-results-comparable.md#retry-retest-and-sweep) says what a second run of the same unit means. [Where your data goes](where-your-data-goes.md) shows the files.
