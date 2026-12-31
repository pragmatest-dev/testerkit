# Compare two runs

At the end you know what differs between two runs: a reading, a limit, a step or the configuration. You need the IDs of both; [Find a run](find-a-run.md) shows how to get them.

The two examples are of a power board tested without real instruments. In the first, a board passed and later failed. In the second, a multimeter stopped replying.

## Run pages

For a short test, start the operator UI with `testerkit serve` and open both runs from **Results**, each in its own browser tab. Compare:

- the part number, the station and the hostname of the test computer, at the top
- the **Steps** tab: the first step with another outcome, and its **Message**
- the **Measurements** tab: readings and limits, without the conditions; for a sweep, use `testerkit show`, which prints them

For a long test, a list of the differences is quicker to read.

## Exports

[Export](exports.md) both runs as CSV files:

```bash
testerkit export 3ebf4636-4c54 -f csv
testerkit export f0eb3a94-f69c -f csv
```

```text
Matched run 3ebf4636-4c54 (25 events)
Exported: exports/csv/3ebf4636.csv
Matched run f0eb3a94-f69c (25 events)
Exported: exports/csv/f0eb3a94.csv
```

The events are the entries the run saved; you can ignore the count here. Each file has one line per reading, with its limits and the inputs it was taken at.

## Measurement difference

TesterKit has no command that compares two runs. This script pairs the readings by step, name and inputs, and prints the pairs that differ:

```python
# compare_runs.py
import csv
import sys


def load(path):
    """Read one export: {name of the reading: (value, outcome, limits)}."""
    readings = {}
    with open(path, newline="") as file:
        for row in csv.DictReader(file):
            # The inputs of a sweep are in columns called input_...
            inputs = [f"{name}={value}" for name, value in row.items() if name.startswith("input_") and value]
            name = " ".join([row["step_name"], row["measurement_name"], *inputs])
            limits = f"{row['limit_low'] or '-'} to {row['limit_high'] or '-'}"
            # A later attempt replaces an earlier one.
            readings[name] = (f"{row['value']} {row['unit']}", row["outcome"], limits)
    return readings


good = load(sys.argv[1])
bad = load(sys.argv[2])

for name in good | bad:
    if name not in good or name not in bad:
        print(f"{name}: only in the {'good' if name in good else 'bad'} run")
        continue
    value_1, outcome_1, limits_1 = good[name]
    value_2, outcome_2, limits_2 = bad[name]
    if value_1 != value_2 or outcome_1 != outcome_2:
        note = f"  <-- {outcome_1}, then {outcome_2}" if outcome_1 != outcome_2 else ""
        print(f"{name}: {value_1} -> {value_2}{note}")
    if limits_1 != limits_2:
        print(f"{name}: limits changed, {limits_1} -> {limits_2}")
```

Give it the good run first:

```bash
python compare_runs.py exports/csv/3ebf4636.csv exports/csv/f0eb3a94.csv
```

```text
rail_across_input v_rail input_vin=4.5: 3.231 V -> 3.232 V  <-- passed, then failed
rail_across_input v_rail input_vin=4.5: limits changed, 3.2 to 3.4 -> 3.25 to 3.4
rail_across_input v_rail input_vin=5.0: limits changed, 3.2 to 3.4 -> 3.25 to 3.4
rail_across_input v_rail input_vin=5.5: 3.312 V -> 3.311 V
rail_across_input v_rail input_vin=5.5: limits changed, 3.2 to 3.4 -> 3.25 to 3.4
```

The readings differ by 1 mV at most. The board failed because the low limit was raised from 3.2 to 3.25 V.

In the second example, readings are missing:

```bash
python compare_runs.py exports/csv/5c5e1b38.csv exports/csv/ccc399f9.csv
```

```text
rail_across_input v_rail input_vin=4.5: 3.24 V -> 3.235 V
rail_across_input v_rail input_vin=5.0: 3.309 V -> 3.308 V
rail_across_input v_rail input_vin=5.5: 3.315 V -> 3.313 V
ripple ripple: only in the good run
idle_current i_idle: only in the good run
```

The step `ripple` errored before it had a reading, and that ended the run. `testerkit show` prints the reason, `TimeoutError: no reply from the DMM`.

- **After a retry, the last reading counts.** It replaces the earlier ones.
- **Inputs must be written the same way.** `5` in one run and `5.0` in the other don't pair up.
- **Step names must be unique.** If two [called sequences](../sequences/called-sequences.md) have a step of the same name, the later one replaces the earlier. The same happens without a sequence when two files have a test of the same name. The column `step_target` names the file of each reading: add `row["step_target"]` to the name the script builds to keep them apart.

## Configuration difference

If limits changed, the configuration tells you which file did. The [Configuration tab](../operator-ui/run-page.md#configuration-tab) of each run compares its files with git. To compare two runs from the command line, start from the file. Each `pytest` run saves a [`run_config.json`](../data/run-configuration.md). This prints its place under `files/` in the [data directory](../data/data-directory.md), and needs the whole run ID:

```bash
testerkit files --run-id 3ebf4636-4c54-4037-b8da-b76f05775c5a
```

Run it for the other run too. Then compare the `content_hash` of each section in the two files: a short code computed from the content, so two equal codes mean the same content. The hashes are shortened here:

| Section | Passed run | Failed run |
|---|---|---|
| project `power-board` | `4009ebfe` | `4009ebfe` |
| station `bench_1` | `04c88aac` | `04c88aac` |
| sequence `rail` | `c21fdce1` | `6dd34413` |

Only the sequence `rail` changed, the file with the limits. If all are the same, compare [the other settings](../data/run-configuration.md#configuration-comparison). A limit written in the test code isn't in this file; compare the git commits of the runs.

## Related pages

- [Comparable results](comparable-results.md): when two readings belong together.
- [Diagnosis](diagnosis.md): one failed reading against all other runs.
- [Trace a limit](../limits/trace-a-limit.md): find where a limit came from.
