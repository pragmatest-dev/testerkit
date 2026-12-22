# Compare two runs

When a unit fails, the quickest clue is often a run that passed. Put the two side by side and look for what's different.

Pick a good run that's as close as you can get to the bad one: same test, same part, same station. The more that differs between them, the less each difference tells you. If the same unit keeps changing its answer, see [Find flaky tests](find-flaky-tests.md) instead.

## Look at both runs

Start on screen, because the cause is often visible before you reach the readings. Start the operator UI with `testerkit serve` and open each run from the [results page](../../reference/operator-ui/results/list.md) in its own browser tab. If you want an earlier run of the same unit, its **UUT History** tab lists them.

| Compare | Because |
|---|---|
| Part number and hostname, at the top of the page | A different part or station may explain everything |
| **Steps** tab | The first step with a different outcome is where to look |
| **Message** column on that step | An error, such as a meter that didn't reply, isn't a bad reading |

## List every reading that changed

On a long test, the interesting difference may be a reading that still passed. A list finds it faster than scrolling two tables.

Get both run IDs from `testerkit runs`, then export each run:

```bash
testerkit export 13e9dd89 -f csv
testerkit export f1ca9a7a -f csv
```

This script prints the readings that differ:

```python
# compare_runs.py
import csv
import sys


def load(path):
    readings = {}
    with open(path, newline="") as file:
        for row in csv.DictReader(file):
            inputs = [f"{k[6:]}={v}" for k, v in row.items() if k.startswith("input_") and v]
            name = " ".join([row["step_name"], row["measurement_name"], *inputs])
            limits = f"{row['limit_low'] or '-'} to {row['limit_high'] or '-'}"
            # a later attempt replaces an earlier one
            readings[name] = (f"{row['value']} {row['unit']}", row["outcome"], limits)
    return readings


good, bad = load(sys.argv[1]), load(sys.argv[2])
missing = ("no reading", "", "")

for name in good | bad:
    a, b = good.get(name, missing), bad.get(name, missing)
    if a != b:
        note = "  <-- outcome changed" if a[1] != b[1] else ""
        print(f"{name}: {a[0]} -> {b[0]}{note}")
        if a[2] != b[2] and missing not in (a, b):
            print(f"    limits changed: {a[2]} -> {b[2]}")
```

Give it the good run first:

```bash
python compare_runs.py exports/csv/13e9dd89.csv exports/csv/f1ca9a7a.csv
```

```text
test_idle_current i_idle: 12.1 mA -> 12.6 mA
test_ripple ripple: 32.0 mV -> 37.0 mV
test_load v_load: 3.28 V -> 2.4 V  <-- outcome changed
```

## Read the differences

Here only `v_load` changed its outcome. The rail is fine at idle and drops to 2.4 V under load, so start with the load path. The small shifts in `i_idle` and `ripple` are what you'd expect between two different units.

| What you see | Where to look |
|---|---|
| One reading moved a lot | The part of the board that reading covers |
| Many readings moved together | Something they share: the supply, the meter or a ground |
| `limits changed` | The test, not the unit. Someone edited the limits between the runs |
| `no reading` in the bad run | The test stopped before it measured, or never started because an earlier step stopped the run. Check the step's message |

## Good to know

- **Only the last attempt counts.** If a test was [retried](../execution/retries.md), the script compares its final reading.
- **Sweeps are matched by their inputs.** The reading at 5.0 V is compared with the other run's reading at 5.0 V, even if the sweep has changed.
- **Commit the script, and add `exports/` to `.gitignore`.** A file git doesn't know about counts as an uncommitted change, and your next production run is saved as `development`.
- **A run with no readings has no file to export.** Its **Steps** tab shows why.
- **Test names must match.** A test that was renamed shows up twice, with `no reading` on one side each time.
