# Ask an agent about results

At the end, you can have an AI assistant find [runs](../runs/runs.md), show why a unit failed and get the yield. You need an assistant that is [connected to TesterKit](connect-an-agent.md), and saved runs.

The assistant only reads here. No instrument is contacted. PB-100 is a power board, and `v_rail` is its 3.3 V supply rail. The results were made without real instruments, with one unit, SN105, set to read high. The tool calls are ones that answer the request; your assistant may choose others.

## Run search

```text
Which PB-100 boards failed?
```

```text
testerkit_runs(action="list", uut_part_number="PB-100", outcome="failed")
```

It returns the newest runs first, at most 50 unless the assistant asks for more. The same list on the command line, without some columns:

```text
$ testerkit runs --outcome failed --uut-part-number PB-100
Run ID         Started                    UUT Serial      Outcome
d956083c-bd5f  2026-12-25T23:02:54-0700   SN105           failed
2c3598d0-b43d  2026-12-25T23:02:51-0700   SN105           failed
```

Name the part, the unit, the station or the phase in your question. Each is a filter, and the names have to match exactly.

## Failure

```text
Why did run d956083c fail? Show me the readings.
```

```text
testerkit_history(run_id="d956083c")
```

The start of the ID is enough when only one run has it. The answer's `text` begins:

```text
v_rail: SN105 read 3.44 V [failed], limit 3.2 to 3.4 V
5 other units measured at these conditions and read 3.29 to 3.32 V; 0 failed. This unit has 1 other reading here.
```

It also holds the single readings, and patterns: which variables, such as the unit or the order of the runs, changed together with the reading. For each it gives a chance: near 0, the pattern is unlikely to be an accident; near 1, it says nothing. The command `testerkit history d956083c` prints the same data, here only the patterns:

```text
Patterns (chance near 0 is unlikely to be chance):
  run order (chance 0.045): high 3.445 V (2), middle 3.31 V (3), low 3.295 V (2)
  uut_serial_number (chance 0.403): SN105 3.445 V (2), SN104 3.32 V (1), SN103 3.31 V (1), SN102 3.3 V (1), SN106 3.3 V (1), SN101 3.29 V (1)
```

**It names no cause.** The assistant draws the conclusion. Here SN105 read high twice, but those were also the last two runs, so a bench that has drifted would look the same. Measure a good unit again on this bench to tell the two apart.

It also lists what was never recorded, such as `uut_lot_number`. The assistant can't compare lots if the runs don't name them.

## Measurement history

```text
How has v_rail changed over the last weeks?
```

```text
testerkit_measurement_identities()
testerkit_input_sets(step_path="rail_within_spec", measurement_name="v_rail")
testerkit_input_set_days(step_path="rail_within_spec", measurement_name="v_rail", since="2026-12-01", input_set_codes=["d751713988987e93"])
```

The first call finds the exact name of the measurement and its step. The second lists the sets of conditions it was measured under, such as an input voltage, each with a code. The third gives the count, mean, lowest and highest value for each day, with passed and failed readings apart. The commands have the same names: `testerkit measurement-identities`, `testerkit input-sets` and `testerkit input-set-days`.

## Metrics

**Name the [phase](../profiles/phases.md) in your question.** Without one, `development` runs are left out as soon as the data includes another phase, and the yield changes.

```text
What is the first-pass yield of PB-100 in development? How many boards is that?
```

```text
testerkit_metrics(action="yield", uut_part_number="PB-100", test_phase="development")
```

The answer, shortened:

```json
{"data": [{"uut_part_number": "PB-100", "test_phase": "development", "total_runs": 7, "unique_serials": 6, "first_pass_total": 6, "first_pass_passed": 5}]}
```

5 of 6 units passed at the first try, 83.3 %. SN105 was tested twice and counts once.

Ask for the count with every percentage. On the command line, `testerkit metrics yield --uut-part-number PB-100 --test-phase development` prints the yield in the column `FPY`, here `83.3%`.

## Answer check

- Ask for the run IDs, and open one: "Give me the link to that run." `testerkit_open` returns its address in the [operator screens](../operator-ui/tour.md), which you start with `testerkit serve`.
- The saved run is the record. If the assistant's words and the run differ, the run counts.
- What the assistant reads goes to its model. See [Data sent out](index.md#data-sent-out).

## Related pages

- [Diagnosis](../analysis/diagnosis.md): what the history of a failure shows.
- [Metrics](../analysis/metrics.md): how each number is computed.
- [MCP tools](../reference/mcp-tools.md): every tool and filter.
