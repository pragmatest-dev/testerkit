# Diagnosis

A diagnosis is the evidence TesterKit collects around a failed reading: the same reading in other runs, and what was different about those runs. For a rail voltage of 3.17 V, that is the rail voltage of every other board under the same conditions, with each board's lot, station and operator. The command and the tool for it are called `history`. It gives the evidence and no cause: a further test has to confirm what the cause is.

## Reading history

Board SN008 failed because `v_rail`, its 3.3 V supply rail, was too low at an input voltage (`vin`) of 4.5 V. This prints the diagnosis of that [run](../runs/runs.md), here without its last part. The readings were made without real instruments:

```bash
testerkit history 39cf2c0e-0a24
```

```text
Run 39cf2c0e-0a24  UUT SN008

rail_across_input v_rail at vin=4.5: 3.17 V [failed]
8 other units measured at these conditions and read 3.224 to 3.305 V; 0 failed. This unit has 1 other reading here.
  run,started,uut_serial_number,uut_lot_number,value (V),outcome
  7a8f9255-bd7e,2026-12-25 22:45,SN001,A,3.302,passed
  d2708740-cdfb,2026-12-25 22:45,SN002,A,3.298,passed
  1c705494-8a94,2026-12-25 22:45,SN003,A,3.305,passed
  e222bd09-eaa3,2026-12-25 22:45,SN004,A,3.3,passed
  3ebf4636-4c54,2026-12-25 22:45,SN005,B,3.231,passed
  2b12af6f-2b31,2026-12-25 22:45,SN006,B,3.224,passed
  ac5b0830-8138,2026-12-25 22:45,SN007,B,3.24,passed
  39cf2c0e-0a24,2026-12-25 22:45,SN008,B,3.17,failed
  41c867f7-5735,2026-12-25 22:45,SN008,B,3.31,passed
  da07fa4a-2eee,2026-12-25 22:45,SN009,B,3.235,passed
Patterns (chance near 0 is unlikely to be chance):
  uut_lot_number (chance 0.075): A 3.3013 V (4), B 3.235 V (6)
  run order (chance 0.592): low 3.3017 V (3), middle 3.2488 V (4), high 3.2383 V (3)
  uut_serial_number (chance 1.0): SN003 3.305 V (1), SN001 3.302 V (1), SN004 3.3 V (1), ..., SN009 3.235 V (1), SN005 3.231 V (1), SN006 3.224 V (1)
```

`rail_across_input` is the [step](../sequences/steps.md) that took the reading. In this example, most boards of lot B read lower than those of lot A, also the ones that passed. SN008 itself read 3.31 V when it was tested again.

Without a further option, every failed reading of the run gets such a block, except an attempt of a sweep that a retry replaced. `--measurement-name v_rail` shows that measurement at every condition, passed or failed. If nothing failed, the command says so:

```text
Run 7a8f9255-bd7e-4dcd-a260-9d4da8c0f83b has no failed reading. Name a measurement to look at one that passed.
```

## Compared readings

The table has one line per reading, oldest first. It holds readings of the [same measurement under the same conditions](comparable-results.md), from finished runs with the same part number and the same [phase](../profiles/phases.md), or stage of testing.

A column appears only for a fact that changed between the readings. Facts that always changed together share one column. All boards were tested on one station, so the table has no station column. Besides what the run says about the unit, bench and code, a column can be an instrument's serial number or a value that the test [observed](../tests/inputs-and-outputs.md#outputs).

**Readings with another limit are in the table too.** The limit then becomes a column.

**All numbers are in the unit of the reading you ask about.** Readings and limits saved in another unit of the same quantity, such as mV beside V, are converted. A reading in a unit that doesn't convert is left out of the table and the patterns, and the line above the table names it. In the second table, such a value is written with its unit.

After the patterns, the command prints a second table, `Every check of every run`. It has one line per run and one column per reading of this run, and shows if a board is unusual in one reading or in many. An `F` marks a failed one.

## Patterns

A pattern compares the average reading for each value of one fact, such as lot A and lot B. The number of readings is in brackets. Numbers with more than three different values, such as the run order, are put into three groups: low, middle and high.

`chance` says how easily such a difference comes up by accident. TesterKit shuffles the readings 200 times and counts how often any fact in the table fits the shuffled readings as well as this one fits the real ones. 0.075 means in about 7% of the shuffles. Near 1, the pattern says nothing. Here 0.075 is a hint, so check it with a further test, such as measuring more boards of both lots.

## Restrictions

- **A low chance is not a cause.** Lot B may also have been tested later or by another operator.
- **Only one fact is compared at a time.** A fault that needs two together, such as one fixture at one station, shows in the table only.
- **Only recorded facts can appear.** Without lot numbers there would be no lot pattern here.
- **The table holds the 150 readings nearest in time.** The answer of the tools below counts the ones left out.
- **The run must have ended.** Before that, the command prints only `has not finished. Diagnose it when it has.` after the run ID.

## Commands and tools

| Where | Name |
|---|---|
| Command line | `testerkit history` |
| [MCP tools](../reference/mcp-tools.md), for AI agents | `testerkit_history` |
| [HTTP API](../reference/http-api.md) | `GET /api/runs/{run_id}/history` |

The operator UI has no screen for it.

The MCP tool, the HTTP API and the command with `--json` also give what the plain command leaves out: the facts that never changed, those that always changed together, so that the data can't tell them apart, and some that were never recorded, such as the fixture's serial number. The plain command also prints only the newest 40 lines of each table and the ten strongest patterns; `--json` has all of them.

## Related pages

- [Failed units](failed-units.md): the steps to take when a unit fails.
- [Comparable results](comparable-results.md): what counts as the same reading.
- [Ask an agent about results](../ai-agents/ask-about-results.md): let an AI agent read the evidence.
