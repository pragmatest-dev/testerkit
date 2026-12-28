# Step selection

Step selection is running only some [main](steps.md) of a [sequence](sequences.md), chosen on the command line. For example, `pytest sequences/warm_board.yaml::input_current` runs the step `input_current` of `warm_board`.

The selected steps keep the limits and other settings that the sequence gives them. Without the sequence, a test whose limit is only in that file would save its reading without judging it. That includes a test started from an editor, which passes the test's path to pytest.

## Narrowed run

A narrowed run follows the sequence, but leaves steps out. This one uses the [warm board sequence](dependencies.md#requirement), which has the steps `rail`, `input_current`, `burn_in` and `rail_warm`:

```bash
pytest -v sequences/warm_board.yaml::input_current
```

Among other lines, pytest prints the sequence, the selection and the steps that run:

```text
sequence:  warm_board   (named by its step, narrowed by sequences/warm_board.yaml::input_current)
collecting ... collected 6 items / 3 deselected / 3 selected

sequences/warm_board.yaml::power_on PASSED
sequences/warm_board.yaml::input_current PASSED
sequences/warm_board.yaml::power_off PASSED
```

You can select steps in these ways. The order stays the one in the file.

| Selection | Example | Selects |
|---|---|---|
| Step id | `sequences/warm_board.yaml::rail` | that step |
| Test path | `tests/test_power_board.py::test_rail` | every step that runs the test: `rail` and `rail_warm` |
| Name | `-k rail` | steps with `rail` in their name: `rail` and `rail_warm` |
| Mark | `-m slow` | steps with the mark `slow`: none here, until you add it as in [Marks](marks.md#step-marks) |

[`-k` and `-m`](https://docs.pytest.org/en/stable/how-to/usage.html#specifying-which-tests-to-run) are pytest's options. In a sequence, `-k` looks at the step's name and at the name of its test, so `-k test_rail` selects `rail` and `rail_warm`.

A step id also chooses the sequence. The other ways narrow the one that [the run follows](../runs/run-selection.md): from `--sequence`, a [profile](../profiles/profiles.md) or `default_sequence` in `testerkit.yaml`. If there is none, a test path starts a plain pytest run without the sequence's settings.

If the default sequence has no step for a test, the run stops:

```text
ERROR: test path: tests/test_power_board.py::test_ripple names no step of sequence 'warm_board', which this run follows (default_sequence)
  Fix: add a step for the test, or run it without the sequence (--no-sequence)
```

With `--no-sequence`, pytest runs the test without the sequence's limits, setup and cleanup, so the sequence doesn't switch the supply on or off.

If the sequence comes from `--sequence` or a profile, the run doesn't stop with an error: pytest reports every step as `deselected`, and no run is saved. A line says which steps exist, as it does when `-k` or `-m` leaves no step:

```text
sequence 'warm_board': `tests/test_power_board.py::test_ripple` leaves none of its steps, which are power_on, rail, input_current, burn_in, rail_warm, power_off. Name a step or its test.
No step of the sequence runs tests/test_power_board.py::test_ripple: add one, or run it without the sequence (--no-sequence).
```

## Required steps

**Running one step also runs `setup`, which can power the board.** These steps run although you didn't select them:

- **The steps that a selected step [requires](dependencies.md),** and the ones those require. `rail_warm` requires `burn_in`, which requires `rail`, so selecting `rail_warm` runs all of them. `-k "not burn_in"` runs `burn_in` too, for the same reason.
- **[Setup and cleanup](setup-and-cleanup.md).** If you select only the setup step `power_on`, `power_off` still runs.

## Step ids

A step id is the sequence file, `::` and the step's name, as `pytest -v` prints it. You can give more than one id, but only from one sequence.

`temps` is a sequence that [calls another one twice](steps.md#step-path), as `cold` and `warm`. `rail` [sweeps `vin`](write-a-sequence.md#sequence-file).

| Id | Runs |
|---|---|
| `sequences/warm_board.yaml` | the whole sequence |
| `sequences/temps.yaml::warm` | the call `warm`, with all the steps in it |
| `sequences/temps.yaml::warm/rail_5v` | one step inside that call |
| `"sequences/rail.yaml::rail_holds_across_input[vin=5.0]"` | one vector of a [sweep](../tests/sweeps.md): the step with only that value |

An unknown name stops the run (the path is shortened):

```text
ERROR: sequences/warm_board.yaml: test path: sequence 'warm_board' has no step 'rail_wram'
  Fix: did you mean 'rail_warm'?
```

## Recorded omissions

The saved run lists every step of the sequence. A step that was left out is `skipped`, with the selection as the reason. `testerkit show` prints for the run above:

```text
Step Results:
   0. power_on [setup]: done
   1. rail [main]: skipped
      not selected (narrowed by sequences/warm_board.yaml::input_current)
   2. input_current [main]: passed (1 measurements)
   3. burn_in [main]: skipped
      not selected (narrowed by sequences/warm_board.yaml::input_current)
   4. rail_warm [main]: skipped
      not selected (narrowed by sequences/warm_board.yaml::input_current)
   5. power_off [cleanup]: done
```

**The outcome of this run is `passed`,** because the steps left out don't count against it. To see whether a unit had the whole test, look at its steps too.

## Phase policy

By default, a run with steps left out doesn't start in a [phase](../profiles/phases.md) other than `development`:

```text
ERROR: phase 'production': the run does not start:
  - requirement 'all_steps_selected' (built in): steps were left out: rail, burn_in, rail_warm. Fix: run the whole sequence, or set `all_steps_selected: false` under phases.production in testerkit.yaml
```

`--no-sequence` counts as leaving out every step if the project has a `default_sequence`. [Policies](../profiles/policies.md#step-selection) has the reason for this policy.

## Related pages

- [Skips](skips.md): leave a step out in a file, with a reason of your own.
- [Debug a test](../tests/debug-a-test.md): run one step while you look for a fault.
- [Run a test](../runs/run-a-test.md): start a run and find its results.
- [VS Code](../integrations/vs-code.md): run steps from the editor.
