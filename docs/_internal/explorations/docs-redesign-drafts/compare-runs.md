# Compare two runs

When a unit fails, the quickest clue is often a run that passed. Put the two side by side and look for what's different.

Pick a good run that's as close as you can get to the bad one: same test, same part, same station. The more that differs between them, the less each difference tells you: see [What makes results comparable](../fundamentals/what-makes-results-comparable.md). If the same unit keeps changing its answer, see [Find flaky tests](find-flaky-tests.md) instead.

> **Draft note, remove before publishing.** Checked on main `4cdfcd39`, run 2026-12-23. Outputs are trimmed to the lines that matter.

## Look at both runs

Start on screen, because the cause is often visible before you reach the readings. Start the operator UI with `testerkit serve` and open each run from **Results** in its own browser tab. If you want an earlier run of the same unit, its **UUT History** tab lists them.

| Compare | Because |
|---|---|
| Part number and hostname, at the top of the page | A different part or station may explain everything |
| **Steps** tab | The first step with a different outcome is where to look |
| **Message** column on that step | An error, such as a meter that didn't reply, isn't a bad reading |
| **Measurements** tab | It shows each reading with its limits. The limits may differ too |

For a short test that is all you need.

## List every reading that changed

On a long test, the interesting difference may be a reading that still passed. A list finds it faster than scrolling two tables.

Get both run IDs from `testerkit runs`, then export each run:

```bash
testerkit export cff50183-432d -f csv
testerkit export 352353a4-7093 -f csv
```

The script [at the end of this page](#the-script) pairs each reading with the same reading in the other run, by test, name and input values, and prints the pairs that differ. Give it the good run first:

```bash
python compare_runs.py exports/csv/cff50183.csv exports/csv/352353a4.csv
```

```text
test_idle_current i_idle: 12.1 mA -> 12.6 mA
test_ripple ripple: 32.0 mV -> 37.0 mV
test_load v_load: 3.28 V -> 2.4 V  <-- passed, then failed
```

## Read the differences

Only `v_load` changed its outcome. The rail drops to 2.4 V under load, so start with the load path.

Are the other two shifts small enough to ignore? Compare each with the room that was left to its limit. Ripple went from 32 to 37 mV with a limit of 50, so it used 5 of the 18 mV that were left. The idle current used 0.5 of 2.9 mA. If you aren't sure, compare the good run with a third good board: a shift you also see there is normal.

| What you see | Where to look |
|---|---|
| One reading moved much further than it does between good boards | The part of the board that reading covers |
| Many readings moved together | Something they share: the supply, the meter or a ground |
| `limits changed` | The test, not the unit. Someone edited the limits between the runs |
| `only in the good run` | The test stopped before it measured, or never started because an earlier step stopped the run. Check the step's message |

## Good to know

- **Two things that change together can't be told apart.** If all bad boards came from fixture B and also from one lot, change one of the two and test again.
- **Only the last attempt counts.** If a test was [retried](../build-tests/retries.md), the script compares its final reading.
- **Sweeps are matched by their inputs, exactly as written.** The reading at 5.0 V is compared with the other run's reading at 5.0 V. But `5` and `5.0` count as different inputs, so a sweep written `[5]` in one run and `[5.0]` in the other shows as readings that are only in one run.
- **Answers given before the run aren't compared.** The export has them in columns that start with `run_input_`, such as [the room temperature](../run-and-operate/production-runs.md#ask-for-more-than-a-serial-number). Look there when many readings moved together.
- **[A renamed test or reading](../fundamentals/what-makes-results-comparable.md#the-same-measurement) matches nothing.** It shows up twice, once for each run.
- **A run with no readings has no file to export.** Its **Steps** tab shows why.

## The script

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

WAITS: issue 17. A command that compares two runs would replace the exports and the script.
