# Set up a phase

List a phase, select it for a run, and choose its [policies](policies.md). For what a phase is and why it matters, read [Phases](phases.md).

## Phase declaration

Name it under `phases:` in `testerkit.yaml`:

```yaml
# testerkit.yaml (under phases:)
phases:
  production:
    require_calibration: true
  golden:
```

`golden` is an example, a phase for testing known-good reference units. With nothing under it, it is complete: it has the [default policies](policies.md#default-policies). Under a phase you write only what you want to change. `production` here has the default policies plus calibration.
The policies live only in this file. A profile can choose a phase but can't change its policies.

## Phase selection

Put it in a [profile](write-a-profile.md), so nobody has to type it. The profile's changes to steps are left out here:

```yaml
# profiles/line.yaml
description: Production line
sequence: power_board
test_phase: production
```

```bash
pytest -v --test-profile line --uut-serial-number PB-0001
```

```text
testerkit: phase 'production'
testerkit: requires require_limits (built in)
testerkit: requires require_uut_serial_number (built in)
testerkit: requires require_inputs (built in)
testerkit: requires require_committed_files (built in)
testerkit: requires require_all_steps (built in)
testerkit: requires require_real_hardware (built in)
testerkit: requires require_operator_answers (built in)
testerkit: requires require_calibration (testerkit.yaml:7)

sequences/power_board.yaml::rail[vin=4.5] PASSED                         [ 25%]
sequences/power_board.yaml::rail[vin=5.0] PASSED                         [ 50%]
sequences/power_board.yaml::rail[vin=5.5] PASSED                         [ 75%]
sequences/power_board.yaml::input_current PASSED                         [100%]

testerkit: phase 'production'
4 passed in 1.00s
```

The start lists each policy that is on and where it comes from: `built in`, or a line in your file. [Policies](policies.md) says what each one needs; this run needs committed files and a [calibration date](../stations/track-calibration.md) for each instrument.

Without a profile that names a phase, use `--test-phase production`, the `TESTERKIT_TEST_PHASE` environment variable, or `test_phase` in a [launch request](../runs/launch-requests.md) from the HTTP API or an AI tool. In the [launch form](../operator-ui/launch.md), choose a profile: the form offers the profile's phase, a rehearsal of it, or `development`. A sequence never sets the phase, because the same sequence runs in several.

**A run is saved in the phase it asked for, or it doesn't start.** TesterKit never saves it under another phase. If it did, production's checks would be switched off for a real unit, and the run could still pass. To try a production profile without adding to production's results, ask for a [rehearsal](rehearsals.md): it is saved in the phase, marked as a rehearsal, and doesn't count.

A phase that `testerkit.yaml` doesn't list runs with the default policies, and the start of the run says so:

```bash
pytest -v --sequence power_board --test-phase producton --uut-serial-number PB-0001
```

```text
testerkit: phase 'producton'
testerkit: phase 'producton' is not in testerkit.yaml: default policies apply (did you mean 'production'?)
```

**Check the name.** A mistyped one is saved as a phase of its own, without the policies you wrote for the one you meant.

## Policy settings

Early on you have no limits: you are measuring boards to find out what they should be. Turn that policy off for the phase:

```yaml
# testerkit.yaml (under phases:)
phases:
  characterization:
    require_limits: false
```

```bash
pytest -v --sequence power_board --test-phase characterization --uut-serial-number PB-0001
```

The start of the output also names a default policy that you turned off:

```text
testerkit: phase 'characterization'
testerkit: requires require_uut_serial_number (built in)
testerkit: requires require_inputs (built in)
testerkit: requires require_committed_files (built in)
testerkit: requires require_all_steps (built in)
testerkit: requires require_real_hardware (built in)
testerkit: requires require_operator_answers (built in)
testerkit: require_limits is off for 'characterization' (phases.characterization.require_limits)
```

To turn a policy on, write `true`, in `development` too. [Policies](policies.md) explains each one and when to change it.

## Refused runs

What can be known at launch is checked before an instrument is connected. The problems found are listed together, each with its fix. This example asks for mock instruments and [auto answers](policies.md#mocks-and-auto-answers), and leaves out a step:

```bash
pytest -v --test-profile line --uut-serial-number PB-0001 --mock-instruments --use-auto-answers -k rail
```

```text
ERROR: phase 'production': the run does not start:
  - policy 'require_real_hardware' (built in): mock instruments are on (--mock-instruments, on the command line or in addopts).
    Fix: turn them off for this run, or set `require_real_hardware: false` under phases.production in testerkit.yaml
  - policy 'require_operator_answers' (built in): auto answers are on.
    Fix: drop --use-auto-answers / TESTERKIT_USE_AUTO_ANSWERS / the profile's use_auto_answers, or set `require_operator_answers: false` under phases.production in testerkit.yaml
  - policy 'require_all_steps' (built in): steps were left out: input_current.
    Fix: run the whole sequence, or set `require_all_steps: false` under phases.production in testerkit.yaml
1 deselected in 0.12s
```

No test ran and nothing was powered. No run is saved, so the reasons are only in this output. For an unattended start, keep the log and give the serial number, or the run [waits for one](policies.md#default-policies).

(`-k rail` is pytest's way to [select tests by name](https://docs.pytest.org/en/stable/example/markers.html#using-k-expr-to-select-tests-by-keyword).)

Calibration is the exception. TesterKit has to connect to an instrument to learn which one it is, so this check comes after the list above. It is still before the first step. An instrument that a test asks for only as it runs is [checked when the test asks](policies.md#instrument-calibration).

## Saved data

- **The phase,** so that [results from different phases can be kept apart](phases.md#results-by-phase).
- **Which policies were on,** defaults included, so you can see later what a run was held to. They are read at launch and hold for the whole run.
- **For a rehearsal, [that it is one](rehearsals.md#saved-phase),** in the column `run_rehearsal`.
- **The facts the policies check, also when one is off.** A serial number nobody gave stays empty; TesterKit never makes one up. If you turn a policy on later, you can still find the earlier runs that broke it. One thing can't be told apart: a reading without a limit doesn't say whether it came from `verify` or from `measure`, which records a reading without judging it.

## Special cases

- **A sequence or profile sent inside a launch request isn't committed,** so `require_committed_files` refuses it.
- **`--no-sequence` leaves out every step** if the project's default sequence would have run, so `require_all_steps` refuses it.
- **A fake written in Python is not seen,** such as a `MagicMock` or pytest's [`monkeypatch`](https://docs.pytest.org/en/stable/how-to/monkeypatch.html). Nor is a module or data file that isn't in git and that a test opens only while it runs.
- **A sequence that fakes a fault with `mocks:` runs only in a phase that has [`require_real_hardware`](policies.md#real-hardware) off,** such as `development`. Give it a profile of its own.
- **Results sent by another program carry the phase as a label.** The test has already happened, so no policy is enforced. A name that `testerkit.yaml` doesn't list gives a warning.

## Related pages

- [Write a profile](write-a-profile.md): name a phase, a sequence and its limits once, and choose them with one flag.
- [Production setup](production-setup.md): what to set up so that runs count as production.
- [Configuration reference](../reference/project-file.md): every key of `testerkit.yaml`.
