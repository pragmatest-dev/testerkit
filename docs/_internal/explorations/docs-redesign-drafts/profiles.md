# Profiles

A profile is a named set of changes to a [sequence](sequences.md), for one situation.

The lab wants five input voltages and the line has time for three. Two copies of the sequence would drift apart within a month. With a profile you keep one sequence and write down only what's different.

If you only ever run a sequence one way, you don't need one.

## Write a profile

This one gives the lab a finer [sweep](sweeps.md), with more input voltages:

```yaml
# profiles/lab.yaml
description: Full range, for the lab
sequence: power_board

steps:
  output_voltage:
    sweeps:
      - vin: {linear: {start: 4.5, stop: 5.5, step: 0.25}}
```

And this one tightens a limit for the line:

```yaml
# profiles/line.yaml
description: Tighter limits for the line
sequence: power_board
test_phase: production
stations: [bench_1]

steps:
  output_voltage:
    limits:
      output_voltage: {low: 3.234, high: 3.366, unit: V}
```

Under `steps`, use the step names from the sequence. Anything you leave out stays as the sequence has it.

## Run with it

```bash
pytest -v --test-profile lab
```

```text
profile:  lab   (--test-profile)
sequence:  power_board   (from profile lab)
sequences/power_board.yaml::output_voltage[vin=4.5] PASSED
sequences/power_board.yaml::output_voltage[vin=4.75] PASSED
sequences/power_board.yaml::output_voltage[vin=5.0] PASSED
sequences/power_board.yaml::output_voltage[vin=5.25] PASSED
sequences/power_board.yaml::output_voltage[vin=5.5] PASSED
sequences/power_board.yaml::input_current PASSED
6 passed
```

To use one whenever you don't name another, set `default_profile` in `testerkit.yaml`.

## What a profile can set

| Key | Use it to |
|---|---|
| `steps` | Change limits, sweeps, retries, params, mocks or `timeout_seconds` of a step, or `skip` it |
| `params` | Set the sequence's own params |
| `test_phase` | Mark the runs as `production`, `validation` and so on |
| `stations` | Refuse any bench that isn't on the list, or built on one that is with `base` |
| `fixture` | Choose the fixture file |
| `on_fail`, `on_error` | [Stop or carry on](order-dependencies-and-stopping.md), for steps that don't say |
| `timeout_seconds` | Limit how long a step may take, for steps that don't say |
| `mock_instruments`, `auto_confirm` | Run without a bench, or without an operator |

## Know which value wins

The same limit can be written in several places. The later one in this list wins:

**the part, the test's marker, the sequence, the step, the profile**

There's one exception. A limit written inside the call, as in `verify("v_rail", value, limit=…)`, beats all of them, and nothing tells you. Keep limits out of the test if a profile has to change them. `testerkit profile show line --json` shows which limits come from the sequence, the step or the profile.

## Good to know

- **Write both `low` and `high`.** A limit in a profile replaces the old one whole. If you only write `low`, there's no upper limit any more.
- **A profile's `sweeps` replaces the step's whole sweep.** `retry` works the same way. Limits and params you don't name stay as they were.
- **A param replaces a sweep of the same name.** `params: {vin: 5.0}` holds `vin` at 5 V. The step's other sweeps still run.
- **The profile picks the phase.** `--test-profile line --test-phase development` stops with an error.
- **A name that isn't in the sequence stops the run,** so you notice when a step was renamed. A misspelled reading name under `limits` isn't caught, and that limit is never used.
- **You can use one without a sequence.** Leave `sequence` out and use the test names under `steps`. `params`, `requires`, `on_fail`, `on_error` and `timeout_seconds` need a sequence. At the top of the profile, the last three are ignored without a warning.
- **The profile's name is saved with the run.** You can always tell which settings a unit was tested with.
