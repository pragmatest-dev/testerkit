# Profiles

A profile is a named set of changes to a [sequence](sequences.md), for one situation.

The lab wants five input voltages and the line has time for three. Two copies of the sequence would drift apart within a month. With a profile you keep one sequence and write down only what's different.

If you only ever run a sequence one way, you don't need one. [Which file a number belongs in](../fundamentals/where-a-limit-comes-from.md#which-file-a-number-belongs-in) helps you decide.

> **Draft note, remove before publishing.** Outputs come from an unfinished build of the phases design (`build/docs-check-phases`, `3efd4f37` plus uncommitted work, run 2026-12-23), trimmed to the lines that matter.

## Write a profile

Start from the sequence:

```yaml
# sequences/power_board.yaml
steps:
  - name: rail
    test: tests/test_power_board.py::test_rail
    sweeps:
      - vin: [4.5, 5.0, 5.5]
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}
  - name: input_current
    test: tests/test_power_board.py::test_input_current
    limits:
      i_in: {high: 0.3, unit: A}
```

The lab gets a finer [sweep](sweeps.md):

```yaml
# profiles/lab.yaml
description: Full range, for the lab
sequence: power_board

steps:
  rail:
    sweeps:
      - vin: {linear: {start: 4.5, stop: 5.5, step: 0.25}}
```

The line gets a tighter limit, and its runs count as production:

```yaml
# profiles/line.yaml
description: Tighter limits for the line
sequence: power_board
test_phase: production
stations: [bench_1]

steps:
  rail:
    limits:
      v_rail: {low: 3.234, high: 3.366, unit: V}
```

| | The sequence | with `lab` | with `line` |
|---|---|---|---|
| `rail`, `vin` | 4.5, 5.0, 5.5 | **4.5, 4.75, 5.0, 5.25, 5.5** | 4.5, 5.0, 5.5 |
| `rail`, limit on `v_rail` | 3.2 to 3.4 V | 3.2 to 3.4 V | **3.234 to 3.366 V** |
| `input_current` | up to 0.3 A | up to 0.3 A | up to 0.3 A |

**What you name is replaced whole. What you don't name stays.** Name `v_rail` with only a `low`, and its old `high` is gone: a rail far too high passes.

A profile belongs to one sequence, because the names under `steps` are that sequence's steps. Asking for another one is an error:

```text
ERROR: --sequence: --sequence 'other' conflicts with profile 'line', which runs sequence 'power_board'
  Fix: drop --sequence, or pick a profile for 'other' (--test-profile)
```

## Run with it

```bash
pytest -v --test-profile lab
```

```text
profile:  lab   (--test-profile)
sequence:  power_board   (from profile lab)
testerkit: phase 'development'
sequences/power_board.yaml::rail[vin=4.5] PASSED
sequences/power_board.yaml::rail[vin=4.75] PASSED
sequences/power_board.yaml::rail[vin=5.0] PASSED
sequences/power_board.yaml::rail[vin=5.25] PASSED
sequences/power_board.yaml::rail[vin=5.5] PASSED
sequences/power_board.yaml::input_current PASSED
6 passed
```

To use one whenever you don't name another, set `default_profile` in `testerkit.yaml`.

## A profile carries a phase

`test_phase` says which [phase](../fundamentals/phases.md) the runs are for. That decides the rules they must meet, and which results they are counted with. `lab` names none, so its runs are `development` and don't count.

A profile chooses a phase. It can't change the phase's rules, which are in `testerkit.yaml` for everybody. The name must be declared there.

You can also try such a profile without the run counting: see [Try a production run without it counting](../fundamentals/phases.md#try-a-production-run-without-it-counting). Mocks and auto-confirm are only for `development`.

`development` is the only phase you can switch to, and only by typing the flag, or when you start the run from the operator UI, the HTTP API or an AI tool. Any other name is refused, because the limits in the profile were chosen for its own phase:

```text
ERROR: test_phase: --test-phase 'golden' conflicts with profile 'line', which sets test_phase 'production'
  Fix: drop the flag (the profile picks the phase), give --test-phase development to run it
  without the phase's rules, or pick another profile
```

## What a profile can set

| Key | Use it to |
|---|---|
| `steps` | Change limits, sweeps, retries, params, mocks or `timeout_seconds` of a step, or `skip` it |
| `params` | Set the sequence's own params |
| `test_phase` | Choose the phase the runs are for |
| `stations` | Refuse any bench that isn't on the list, or built on one that is with `base` |
| `fixture` | Choose the fixture file |
| `on_fail`, `on_error` | [Stop or carry on](order-dependencies-and-stopping.md), for steps that don't say |
| `timeout_seconds` | Limit how long a step may take, for steps that don't say |
| `mock_instruments`, `auto_confirm` | Run without a bench, or without an operator. Only in `development` |

## Know which value wins

A profile does two things:

- **Under `steps` it changes one step, and it wins** over the sequence, the step and the test's marker. (A marker is the `@pytest.mark...` line above a test, a pytest idea: [marking test functions](https://docs.pytest.org/en/stable/how-to/mark.html). In pytest a marker only labels a test. TesterKit's own markers also carry settings.)
- **At the top, `on_fail`, `on_error` and `timeout_seconds` are for steps that don't choose for themselves.** A step that does choose keeps its own.

A limit written inside `verify` beats every file, so keep limits out of the test if a profile has to change them. See [Where a setting comes from](../fundamentals/where-a-setting-comes-from.md#combined-or-replaced). `testerkit profile show line --json` shows which limits come from the sequence, the step or the profile.

## Good to know

- **A profile's `sweeps` replaces the step's whole sweep.** `retry` and `mocks` work the same way. `mocks: []` clears them.
- **A param replaces a sweep of the same name.** `params: {vin: 5.0}` holds `vin` at 5 V. The step's other sweeps still run.
- **A step skipped in a profile is allowed in production.** It is written down and committed. Leaving a step out with `-k` is not.
- **A name that isn't in the sequence stops the run,** so you notice when a step was renamed. A misspelled reading name under `limits` isn't caught, and that limit is never used.
- **You can use one without a sequence.** Leave `sequence` out and use the test names under `steps`. `params`, `requires`, `on_fail`, `on_error` and `timeout_seconds` need a sequence.
- **The profile's name is saved with the run.** You can always tell which settings a unit was tested with, and filter metrics by profile.

WAITS: a fix. Today `on_fail`, `on_error` and `timeout_seconds` at the top of a profile without a sequence are ignored without a warning. They must be refused.

WAITS: Y218 (191). `testerkit sequence show power_board --test-profile line --resolved` will be the one place that shows where each setting comes from.

WAITS: phases. Today a profile that asks for production can be saved as `development`, and there is no `--rehearse`.
