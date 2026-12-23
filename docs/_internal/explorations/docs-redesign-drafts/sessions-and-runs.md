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

Each time you start `pytest` there is one new session, with one run in it. Testing the same unit again is a new session too. To find all the runs of a unit, look for its serial number, not its session.

## Test several units at once

If your [fixture](parts-stations-and-fixtures.md) holds two boards, give it **sites**. A site is one position for a unit. The connections are the same for all, and a site states only what differs:

```yaml
# fixtures/dual_site_bench.yaml
connections:
  vout:
    instrument_role: dmm
    instrument_channel: "1"
    uut_pin: TP_VOUT
  vin:
    instrument_role: psu
    instrument_channel: "1"
    uut_pin: TP_VIN
sites:
  - name: left
  - name: right
    connections:
      vout: {instrument_channel: "2"}
      vin: {instrument_channel: "2"}
```

Then give each unit its serial number. The tests don't change:

```bash
pytest -q --uut-serials left=SN1,right=SN2
```

```text
[site:0] 1 passed in 0.96s
[site:1] 1 passed in 0.96s

Multi-UUT Results
  site[0]: PASS  1 passed in 0.96s
  site[1]: PASS  1 passed in 0.96s

2 sites: 2 passed in 3.13s
```

There are two runs, one for each unit, with their own outcome. They share one session, and each knows its site:

```text
Run ID     UUT Serial   Station      Outcome
30bff5d5   SN2          bench_dual   passed
b7c276fe   SN1          bench_dual   passed
```

Both sites run at the same time. When they share an instrument, one waits while the other uses it.

You need a serial number for each site. If one is missing, nothing is tested:

```text
UUTProviderError: --uut-serials has 1 serial(s) but fixture has 2 site(s)
```

To work on one position alone, use `--site left --uut-serial SN1`.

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

- **Always type the serial numbers, or have them scanned.** Don't put `--uut-serials` in `addopts` in your pytest settings. The runs are then all saved under `UUT001` instead of the serials you gave.
- **Without serial numbers, both units are `UUT001`** in `development`, and you can't tell them apart afterwards. Other [phases](phases.md) ask for one per site.
- **pytest uses "session" too,** for `scope="session"` fixtures. That means one start of pytest, which here is the same thing. With several sites, each site has its own.
- **Two people, two sessions.** If they need the same instrument at the same moment, one waits.

## Open

- OPEN: The phases work changes serial numbers: an unknown one stays empty instead of becoming `UUT001`.
- OPEN: `testerkit export` also takes a session's ID, but with two units it writes both readings into one file, under one unit's serial number. Left out of this page until that's fixed; export each run by its own ID. See the findings.

## Next

[Where your data goes](where-your-data-goes.md)
