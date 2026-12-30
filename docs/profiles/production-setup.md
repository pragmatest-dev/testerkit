# Production setup

At the end of this page, a power board's runs are saved as `production` and held to its [policies](policies.md), what a [phase](phases.md) requires of every run. Start from a [sequence](../sequences/sequences.md) that passes in `development` on a bench with real instruments.

`production` is only an example name. The policies come from declaring a phase, whatever you call it.

## Production phase

Declare the phase and turn on the policies that need something from your bench:

```yaml
# testerkit.yaml (under phases:)
phases:
  production:
    require_fixture_serial_number: true
    require_calibration: true
```

These two are off unless you turn them on. The [default policies](policies.md#default-policies), such as a serial number for each unit, are on already.

Then name the phase in the [profile](write-a-profile.md) you use on the line, with the station and the [fixture](../fixtures/fixtures.md) it's meant for:

```yaml
# profiles/line.yaml
description: Production line
sequence: power_board
test_phase: production
stations: [bench]
fixture: board_fixture
steps:
  rail:
    limits:
      v_rail: {low: 3.234, high: 3.366, unit: V}
```

`bench` is the station in `stations/bench.yaml`. `board_fixture` is a file you write [below](#fixture-and-calibration). If you use no fixture, leave out `fixture`, `require_fixture_serial_number` and the fixture file.

Remove [mocks](../stations/mocks.md), which take the place of instruments and return preset values, from what this profile runs: `mock_instruments: true` in `testerkit.yaml` or the profile, `mock: true` in the station file, and `mocks:` on a step. Leave out `--use-auto-answers` and `use_auto_answers: true` too, which answer the operator's questions automatically. With [any of these](policies.md#mocks-and-auto-answers), the run doesn't start, or it stops at the step that asks for the mock.

## Unit serial numbers

Decide where each unit's serial number comes from:

- **The operator types or scans it** when the run asks.
- **The command gives it,** with `--uut-serial-number PB-0001` or the `TESTERKIT_UUT_SERIAL_NUMBER` environment variable.
- **The unit reports it,** through [a driver of its own](../parts/uut-drivers.md). Then nobody is asked, and a different number given as well stops the run.

TesterKit doesn't check the format, so a scan of the wrong label is accepted. See [Unit identity](../runs/unit-identity.md).

## Required inputs

List what else you want to know about each run, such as who ran it and for which work order:

```yaml
# testerkit.yaml (under required_inputs:)
required_inputs:
  operator_id:
    message: "Scan your badge"
    prompt_type: text
  work_order:
    message: "Scan the work order"
    prompt_type: text
```

`operator_id` is a name TesterKit knows: the answer is saved as the run's operator. Without it, and without `--operator`, the run records the login name of the PC. `work_order` is a name chosen for this project, and its answer is saved with the run. See [Required inputs](../runs/required-inputs.md).

## Fixture and calibration

Say in the [fixture file](../fixtures/wire-a-fixture.md) that each copy of the fixture has a serial number:

```yaml
# fixtures/board_fixture.yaml
name: Power board fixture
serialized: true
```

Without `serialized: true`, `require_fixture_serial_number` has nothing to check and the run starts.

Then give every real instrument the run uses a calibration date, in an [asset file](../stations/track-calibration.md) of its own:

```yaml
# assets/dmm.yaml
instrument: bench_dmm
serial_number: DMM-001
cal_due: 2035-01-01
```

`bench_dmm` is the [instrument definition](../stations/instrument-definitions.md) that the station file names for the multimeter, in `instruments/bench_dmm.yaml`. TesterKit finds the asset file by that definition and the serial number, which the instrument reports or the station file gives.

After a calibration, `testerkit asset cal dmm --due 2036-01-01` changes the date. Commit that change too.

## Production rehearsal

Check with `git status` what you changed, then commit it. Leave out a folder you don't have, and add `stations` or `sequences` if you changed them:

```bash
git add testerkit.yaml profiles fixtures assets
git commit -m "Production setup"
```

If your project doesn't use git, set `require_committed_files: false` under `production` instead.

Then [rehearse](rehearsals.md) with a real board. The rehearsal is held to production's policies and doesn't count:

```bash
pytest -v --test-profile line --rehearse
```

The run asks for everything it wasn't given:

```text
testerkit: Rehearsal of production
testerkit: requires require_limits (built in)
testerkit: requires require_uut_serial_number (built in)
testerkit: requires require_inputs (built in)
testerkit: requires require_committed_files (built in)
testerkit: requires require_all_steps (built in)
testerkit: requires require_real_hardware (built in)
testerkit: requires require_operator_answers (built in)
testerkit: requires require_fixture_serial_number (testerkit.yaml:14)
testerkit: requires require_calibration (testerkit.yaml:15)

[Prompt] Scan your badge
Enter value: op-7

[Prompt] Scan the work order
Enter value: WO-1042

[Prompt] Fixture serial number
Enter value: FX-01

[Prompt] Serial number of the unit under test
Enter value: PB-0001

fixture:  board_fixture   (profile)

sequences/power_board.yaml::rail[vin=4.5] PASSED                         [ 25%]
sequences/power_board.yaml::rail[vin=5.0] PASSED                         [ 50%]
sequences/power_board.yaml::rail[vin=5.5] PASSED                         [ 75%]
sequences/power_board.yaml::input_current PASSED                         [100%]

testerkit: Rehearsal of production
4 passed in 1.20s
```

If nobody is at the bench, give every answer in the command. Otherwise the run waits or, with the `CI` environment variable set, doesn't start. Each required input has an option of its own, such as `--work-order` for `work_order`:

```bash
pytest -v --test-profile line --uut-serial-number PB-0001 --fixture-serial-number FX-01 --operator-id op-7 --work-order WO-1042 --rehearse
```

Most of what can be missing stops the rehearsal before the first step. A `verify` without a limit shows up later, as an errored step. With a calibration date in the past, for example, no step runs:

```text
policy 'require_calibration' (testerkit.yaml:15): instruments are not in calibration:
  dmm: calibration past due (2026-06-01)
```

Correct the cause, commit the change and rehearse again. A failure in a rehearsal [doesn't count in production's first-pass yield](rehearsals.md#saved-phase).

When the rehearsal passes, leave out `--rehearse` and give each unit's own serial number. The runs are then saved as `production`.

## Production checklist

| Check | Details |
|---|---|
| The phase is declared, with the policies you want | [Set up a phase](set-up-a-phase.md) |
| A profile names the phase, the station and the fixture | [Write a profile](write-a-profile.md) |
| No mocks or auto answers | [Mocks and auto answers](policies.md#mocks-and-auto-answers) |
| You know where the unit's serial number comes from | [Unit identity](../runs/unit-identity.md) |
| Required inputs are listed | [Required inputs](../runs/required-inputs.md) |
| The fixture is marked `serialized: true` | [Wire a fixture](../fixtures/wire-a-fixture.md) |
| Every real instrument has a calibration date | [Track calibration](../stations/track-calibration.md) |
| Everything is committed | [Committed test files](policies.md#committed-test-files) |
| A rehearsal passed on this bench | [Rehearsals](rehearsals.md) |

## Related pages

- [Station PC](../deployment/station-pc.md): prepare the computer at the bench.
- [Go live](../deployment/go-live.md): what to check before the first real units.
- [Policies](policies.md): what each policy checks, and why.
