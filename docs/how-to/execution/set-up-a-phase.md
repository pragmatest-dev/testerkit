# Set up a phase

Declare a phase, choose its [policies](../../concepts/execution/policies.md), and rehearse a run in it. For what a phase is and why it matters, read [Phases](../../concepts/execution/phases.md).

## Declare a phase

Name it under `phases:` in `testerkit.yaml`:

```yaml
# testerkit.yaml (under phases:)
phases:
  production:
    instruments_in_calibration: true
  golden:
```

`golden:` with nothing under it is complete: it has the [default policies](../../concepts/execution/policies.md#the-default-policies). Under a phase you write only what you want to change. `production` here has the default policies plus calibration.

The policies live in this one file, for the whole repository. A profile can choose a phase but can't change its policies, so `production` means the same for everybody.

## Choose the phase of a run

Put it in a [profile](profiles.md), so nobody has to type it:

```yaml
# profiles/line.yaml
description: Production line
sequence: power_board
test_phase: production
```

```bash
pytest -v --test-profile line --uut-serial PB-0001
```

```text
testerkit: phase 'production'
testerkit: requires verify_limit_configured (built in)
testerkit: requires unit_serial_recorded (built in)
testerkit: requires required_inputs_recorded (built in)
testerkit: requires files_committed (built in)
testerkit: requires all_steps_selected (built in)
testerkit: requires instruments_in_calibration (testerkit.yaml:7)

sequences/power_board.yaml::rail PASSED                                  [ 50%]
sequences/power_board.yaml::input_current PASSED                         [100%]

testerkit: phase 'production'
2 passed
```

The start lists each policy that is on and where it comes from: `built in`, or a line in your file. The last lines say where the run was saved.

Without a profile that names a phase, use `--test-phase production`, the `TESTERKIT_TEST_PHASE` environment variable, or the phase in a launch request: a start from the [operator UI](../../reference/operator-ui/launch.md), the HTTP API or an AI tool. If nothing names one, the run is `development`. A sequence never sets the phase, because the same sequence runs in several.

**A run is saved in the phase it asked for, or it doesn't start.** TesterKit never saves it under another phase. If it did, production's checks would be switched off for a real unit, and the run could still pass.

## Change a policy

Early on you have no limits: you are measuring boards to find out what they should be. Turn that policy off for the phase:

```yaml
# testerkit.yaml (under phases:)
phases:
  characterization:
    verify_limit_configured: false
```

A policy you don't mention keeps its default. To turn one on, write `true`, in `development` too. [Policies](../../concepts/execution/policies.md) explains each one and when to change it.

## Try a production run without saving it as production

The profile `line` asks for production. You can run it in different ways:

| | The real run | `--rehearse` | `--test-phase development` |
|---|---|---|---|
| Limits, steps and settings | the profile's | the profile's | the profile's |
| Production's policies | enforced | enforced | not used |
| Mocks and auto-confirm | refused | refused | allowed |
| Saved as | `production` | `development` | `development` |
| Use it to | test the unit | check that everything is ready | work on the tests, or run without a bench |

```bash
pytest -v --test-profile line --uut-serial PB-0001 --rehearse
```

```text
testerkit: Rehearsal of production, saved as development
testerkit: requires verify_limit_configured (built in)
...
sequences/power_board.yaml::rail PASSED                                  [ 50%]
sequences/power_board.yaml::input_current PASSED                         [100%]

testerkit: Rehearsal of production, saved as development
2 passed
```

A rehearsal powers the real instruments and the real unit. The only difference is that it's saved as `development`, so it stays out of production's results.

```bash
pytest -v --test-profile line --uut-serial PB-0001 --test-phase development
```

```text
testerkit: phase 'development'

sequences/power_board.yaml::rail PASSED                                  [ 50%]
sequences/power_board.yaml::input_current PASSED                         [100%]

testerkit: phase 'development'
2 passed
```

Both are for one launch: type the flag, or set it in the launch request. In a file or an environment variable they are refused, because a setting somebody forgot would save real production runs as `development`.

`development` is the only phase you can switch a profile to. `--rehearse` is an error together with `--test-phase development`, and when the run would be `development` anyway: there is no other phase to rehearse.

## When a run doesn't start

Everything that can be known at launch is checked before an instrument is connected. You get all the problems at once, each with its fix. For example:

```bash
pytest -v --test-profile line --uut-serial PB-0001 --mock-instruments --auto-confirm -k rail
```

```text
ERROR: phase 'production': the run does not start:
  - mock instruments are on (--mock-instruments, on the command line or in addopts).
    Fix: turn them off for this run
  - auto-confirm is on. Fix: drop --auto-confirm / TESTERKIT_AUTO_CONFIRM / the profile's auto_confirm
  - requirement 'all_steps_selected' (built in): steps were left out: input_current.
    Fix: run the whole sequence, or set `all_steps_selected: false` under phases.production in testerkit.yaml
1 deselected in 0.21s
```

No test ran and nothing was powered. No run is saved, so the reasons are only in this output. For an unattended start, keep the log.

(`-k rail` is pytest's way to [select tests by name](https://docs.pytest.org/en/stable/example/markers.html#using-k-expr-to-select-tests-by-keyword). pytest runs whatever is left. Here, a phase with `all_steps_selected` refuses the run instead.)

Calibration is the exception. TesterKit has to connect to an instrument to learn which one it is, so this check comes after the list above, and still before the first step.

Listing the tests with `--collect-only` is never refused.

## What is saved

- **The phase.** Totals never mix phases.
- **Which policies were on,** defaults included, so you can see later what a run was held to. They are read at launch and hold for the whole run.
- **For a rehearsal, the phase it rehearsed.** `testerkit show` and the run's page say `Rehearsal of production, saved as development`.
- **The facts the policies check, also when one is off.** A serial number nobody gave stays empty; TesterKit never makes one up. If you turn a policy on later, you can still find the earlier runs that broke it. One thing can't be told apart: a reading without a limit doesn't say whether `verify` or `measure` took it.

In `development` the phase says little about a run. The profile's name, also saved, tells you what it was for.

## Good to know

- **"Committed" means every file git tracks in the repository is unchanged, and every file the run loaded is in git.** Notes, exports and caches don't matter. A sequence or profile sent inside a launch request is not committed either.
- **One changed file can stop a line.** An unattended start then tests nothing until somebody looks. Rehearse after every change.
- **A bench without git can't meet `files_committed`.** Set it to `false` for that phase.
- **`skip:` written in a sequence or profile is allowed** by `all_steps_selected`. It is a committed decision, not one made at this launch. `--no-sequence` leaves out every step, so it is refused.
- **A fake written in Python is not seen,** such as a `MagicMock` or pytest's [`monkeypatch`](https://docs.pytest.org/en/stable/how-to/monkeypatch.html). Nor is a module or data file that a test opens only while it runs. Keep those out of production tests.
- **A sequence that fakes a fault on purpose can't run as production.** Give it a profile of its own, in `development`.
- **Rehearsing until a unit passes hides its first failure from first-pass yield.** The rehearsals stay on record under the same serial number.
- **An unattended start without a serial number waits for one.** Give `--uut-serial`, or set `TESTERKIT_UUT_SERIAL`.
- **Results sent from LabVIEW or your own script carry the phase as a label.** The test has already happened, so no policy is enforced. A name you haven't declared gives a warning.

## Next

- [Profiles](profiles.md): name a phase, a sequence and its limits once, and choose them with one flag.
- [Production](../../tutorial/09-production.md): the tutorial step that sets up a production run.
- [Configuration reference](../../reference/configuration.md): every key of `testerkit.yaml`.
