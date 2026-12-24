# Phases

A phase is a stage in a product's testing, plus the rules a run must meet to count as that stage.

A run that breaks a rule does not start, or cannot pass. So when a yield figure says `production`, every run in it had a serial number, committed tests and real instruments. You don't have to remember which runs to leave out.

> **Draft note, remove before publishing.** Checked on main `e48fa091`, run 2026-12-23. Outputs are trimmed to the lines that matter.

## Two kinds of phase

- **`development`** is where you write and try things. It requires nothing, so nothing in it counts.
- **Every other phase** has rules, so its results mean something. Characterization finds out what the design does, validation shows that it meets its spec, and production finds the bad units. You choose the names: `production`, `validation`, `golden`. TesterKit treats them all the same.

You only need a second phase when results have to count.

## Declare a phase

Name it under `phases:` in `testerkit.yaml`:

```yaml
# testerkit.yaml
phases:
  production:
    instruments_in_calibration: true
  golden:
```

`golden:` with nothing under it is complete: it has the [default rules](#the-rules-you-can-change). Under a phase you write only what you want to change. `production` here has the default rules plus calibration.

The rules live in this one file, for the whole repository. A profile can choose a phase but can't change its rules, so `production` means the same for everybody.

## Choose the phase of a run

Put it in a [profile](../build-tests/profiles.md), so nobody has to type it:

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

The start lists each rule and where it comes from: `built in`, or a line in your file. The last lines say where the run was saved.

Without a profile that names a phase, use `--test-phase production`, the `TESTERKIT_TEST_PHASE` environment variable, or the phase in a launch request: a start from the [operator UI](../run-and-operate/launch-a-test.md), the HTTP API or an AI tool. If nothing names one, the run is `development`. A sequence never sets the phase, because the same sequence runs in several.

**A run is saved in the phase it asked for, or it doesn't start.** TesterKit never saves it under another phase. If it did, production's checks would be switched off for a real unit, and the run could still pass.

A name you haven't declared stops the run. Otherwise a typing mistake would drop all of production's rules:

```text
ERROR: test_phase: unknown phase 'prodcution'
  Fix: did you mean 'production'? declared: development, production, golden, characterization.
  To add it, name it under `phases:` in testerkit.yaml
```

## What is always refused

Outside `development`, a run doesn't start with:

- **any mock:** [mock instruments](../build-tests/mock-instruments.md) for the whole run, one instrument marked `mock: true`, or `mocks:` in a test, sequence or profile
- **auto-confirm,** which [answers the operator's questions](../build-tests/operator-prompts.md#run-without-an-operator) for them

No setting allows these. A made-up reading or answer says nothing about the unit.

## The rules you can change

Each is a yes/no setting under a phase. All of them are off in `development`. "Default" is for every other phase.

| Setting | Default | What it demands, and why | If not met |
|---|---|---|---|
| `verify_limit_configured` | on | Every `verify` has a limit. Without one it checks nothing. | The step is errored |
| `unit_serial_recorded` | on | The unit has a serial number, so its results can be found again. | You are asked, or no start |
| `required_inputs_recorded` | on | Everything under [`required_inputs`](../run-and-operate/production-runs.md#ask-for-more-than-a-serial-number) has a value. | You are asked, or no start |
| `files_committed` | on | The test files are committed to git, so the result names the exact version that made it. | No start |
| `all_steps_selected` | on | No step was left out for this launch. A unit that failed one step could otherwise be run again without it, and pass. | No start |
| `fixture_serial_recorded` | off | A fixture marked `serialized: true` has a serial number, so a bad fixture can be traced. | You are asked, or no start |
| `instruments_in_calibration` | off | Every real instrument the run uses is [in calibration](../set-up-the-bench/serial-numbers-and-calibration.md). | No step runs |
| `measurements_linked_to_spec` | off | Every reading names a characteristic or a pin of the part, so you can say which line of the spec it proves. | The step fails |
| `bands_covered` | off | The station's instruments are specified for every condition in the part's spec. If a condition has [another name](where-a-limit-comes-from.md#condition-names-must-match-exactly) in the two files, you get a warning, because it can't be compared. | No start |

The last two need a part. If none is selected the run doesn't start, because a rule nobody could check has not been met.

### Why the limit rule can be turned off

Early on, [no limits exist yet](where-a-limit-comes-from.md#a-limit-you-dont-have-yet): you are measuring boards to find out what they should be. Turn the rule off for that phase, and the same `verify` line saves the reading as [done](outcomes.md) without judging it. When you have limits, the test doesn't change. In `production`, a missing limit is then an error.

```yaml
# testerkit.yaml
phases:
  characterization:
    verify_limit_configured: false
```

`development` works this way already. You get a warning, so a misspelled reading name doesn't go unnoticed:

```text
ConfigWarning: verify('v_rail', ...) has no limit, so it was recorded without judging.
```

You can turn any rule on there too:

```yaml
# testerkit.yaml
phases:
  development:
    verify_limit_configured: true
```

## Try a production run without it counting

The profile `line` asks for production. You can run it three ways:

| | The real run | `--rehearse` | `--test-phase development` |
|---|---|---|---|
| Limits, steps and settings | the profile's | the profile's | the profile's |
| Production's rules | enforced | enforced | not used |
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

A rehearsal powers the real instruments and the real unit. The only difference is that it doesn't count.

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

Both are for one launch: type the flag, or set it in the launch request. In a file or an environment variable they are refused, because a setting somebody forgot would keep good production runs from counting.

`development` is the only phase you can switch a profile to. `--rehearse` is an error together with `--test-phase development`, and when the run would be `development` anyway: there are no rules to rehearse.

## When a run doesn't start

Everything that can be known at launch is checked before an instrument is connected. You get all the problems at once, each with its fix. This launch had three:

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

No test ran and nothing was powered. The refused start is saved and shown in **Results** with its reasons, so a line that stood still overnight can tell you why.

(`-k rail` is pytest's way to [select tests by name](https://docs.pytest.org/en/stable/example/markers.html#using-k-expr-to-select-tests-by-keyword). pytest runs whatever is left. Here, a phase with `all_steps_selected` refuses the run instead.)

Calibration is the exception. TesterKit has to connect to an instrument to learn which one it is, so this check comes after the list above, and still before the first step.

Listing the tests with `--collect-only` is never refused.

## What is saved

- **The phase.** Totals [never mix phases](what-makes-results-comparable.md#the-same-unit).
- **The complete rules of the phase,** with the defaults you didn't write, so you can see later what a run was held to. The rules are read at launch and hold for the whole run.
- **For a rehearsal, the phase it rehearsed.** `testerkit show` and the run's page say `Rehearsal of production, saved as development`.
- **The facts the rules check, also when a rule is off.** A serial number nobody gave stays empty; TesterKit never makes one up. If you turn a rule on later, you can still find the earlier runs that broke it. One thing can't be told apart: a reading without a limit doesn't say whether `verify` or `measure` took it.

In `development` the phase says little about a run. The profile's name, also saved, tells you what it was for.

## Good to know

- **"Committed" means every file git tracks in the repository is unchanged, and every file the run loaded is in git.** Notes, exports and caches don't matter. A sequence or profile sent inside a launch request is not committed either.
- **One changed file can stop a line.** An unattended start then tests nothing until somebody looks. Rehearse after every change.
- **A bench without git can't meet `files_committed`.** Set it to `false` for that phase.
- **`skip:` written in a sequence or profile is allowed** by `all_steps_selected`. It is a committed decision, not one made at this launch. `--no-sequence` counts as leaving out every step.
- **A fake written in Python is not seen,** such as a `MagicMock` or pytest's [`monkeypatch`](https://docs.pytest.org/en/stable/how-to/monkeypatch.html). Nor is a module or data file that a test opens only while it runs. Keep those out of production tests.
- **A sequence that fakes a fault on purpose can't run as production.** Give it a profile of its own, in `development`.
- **[Rehearsing until a unit passes](how-far-to-trust-a-result.md#repeating-until-it-passes) hides its first failure from first-pass yield.** The rehearsals stay on record under the same serial number.
- **An unattended start without a serial number waits for one.** Give `--uut-serial`, or set `TESTERKIT_UUT_SERIAL`.
- **Results sent from LabVIEW or your own script carry the phase as a label.** The test has already happened, so no rule is enforced. A name you haven't declared gives a warning.

## Open

- OPEN: Does the project that `testerkit init --tier factory` writes declare only `production`, or also `validation` and `characterization`? (docs-morning.md, Phases)
- OPEN: The launch form has a **Run as** choice between the real run, a rehearsal and `development`. Does it stay? (docs-morning.md, Phases)
- OPEN: Does a mocked instrument that the run doesn't use stop it? Today it doesn't. (docs-morning.md, Phases)
- OPEN: Does a test path that names every test of a sequence still run its prompt steps? If not, such a run can't start as production. (docs-plan.md, question 1)

## Next

[Production runs](../run-and-operate/production-runs.md) sets up a line step by step. Every key is in the [configuration reference](../reference/configuration.md#phase-requirements).

WAITS: a refused start in **Results** (Y229; how it is kept is undecided). Today such a start leaves nothing: its reasons are only in the output of the launch.

WAITS: a fix. Today, in an installed TesterKit, a step that only records readings without judging them is saved as passed, not done, and so is a run of nothing but such steps.
