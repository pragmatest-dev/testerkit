# 7. Profiles and phases

You run one sequence with different limits, and keep production results apart from the rest. You need the project from [lesson 6](station-and-fixture.md). The instruments are still [mocks](../../stations/mocks.md).

## Starting point

The sequence `power_board` has one limit for the rail, ± 3 %. Every run uses it, and is saved as `development`.

## Profile file

A [profile](../../profiles/profiles.md) is a named set of settings for a run. Create the folder `profiles` and this file:

```yaml
# profiles/development.yaml
description: Wide limits while the board is new
sequence: power_board
test_phase: development
steps:
  rail:
    limits:
      v_rail: {characteristic: rail_3v3, tolerance_pct: 5}
```

It names a sequence, and changes the limit of its step `rail`. Everything it doesn't mention stays as in the sequence. A profile can't add steps or change their order.

## Three profiles

Add two more. The first runs more input voltages, with a wide limit:

```yaml
# profiles/characterization.yaml
description: Record the rail at more input voltages
sequence: power_board
test_phase: characterization
steps:
  rail:
    sweeps:
      - {vin: [4.5, 4.75, 5.0, 5.25, 5.5]}
    limits:
      v_rail: {characteristic: rail_3v3, tolerance_pct: 10}
```

The second has a tight limit, and is only for this bench and this fixture:

```yaml
# profiles/production.yaml
description: Production test
sequence: power_board
test_phase: production
stations: [bench_01]
fixture: board_fixture
steps:
  rail:
    limits:
      v_rail: {characteristic: rail_3v3, tolerance_pct: 2}
```

## Phase

`test_phase` is the [phase](../../profiles/phases.md), the stage of testing the product is in. The profiles here have the names of their phases, but you can choose other names. `development` is built in. Declare the others in `testerkit.yaml`, and choose a profile for runs that name none:

```yaml
# testerkit.yaml
name: "first_board"
data_dir: "data"
mock_instruments: true
default_sequence: power_board
default_station: bench_01
default_fixture: board_fixture
default_profile: development

phases:
  characterization:
  production:
```

With nothing after its name, a phase has the [default policies](../../profiles/policies.md#default-policies). A policy is one thing the phase requires of every run, such as a serial number.

`pytest -v` now uses the profile `development`. The limit is 3.135 V to 3.465 V, which is ± 5 %.

## Refused start

```bash
pytest -v --test-profile production
```

The run doesn't start:

```text
ERROR: phase 'production': the run does not start:
  - policy 'require_real_hardware' (built in): mock instruments are on (mock_instruments in testerkit.yaml). Fix: turn them off for this run, or set `require_real_hardware: false` under phases.production in testerkit.yaml
  - policy 'require_committed_files' (built in): the test files are not committed: not in a git repository with a commit. Fix: commit them, or set `require_committed_files: false` under phases.production in testerkit.yaml
```

A production result from a mock meter would say nothing about the board, so production refuses mocks. You fix both points in the next lesson.

## Rehearsal

To try the limits of a profile now, run it as `development`:

```bash
pytest -v --test-profile production --test-phase development
```

`testerkit show` has production's limit, ± 2 %, and the phase `development`:

```text
Measurements:
  i_in: 0.05 A [passed]  limit <= 0.1
  v_rail: 3.31 V [passed]  limit 3.234 to 3.366  at vin=4.5
  v_rail: 3.31 V [passed]  limit 3.234 to 3.366  at vin=5
  v_rail: 3.31 V [passed]  limit 3.234 to 3.366  at vin=5.5
```

The same option runs the five voltages of `characterization`.

A [rehearsal](../../profiles/rehearsals.md), with `--rehearse`, goes further: it applies production's policies too, and still doesn't count. It needs real instruments, so it has to wait for the [next lesson](real-instruments.md).

## Related pages

- [Write a profile](../../profiles/write-a-profile.md): everything a profile can change.
- [Set up a phase](../../profiles/set-up-a-phase.md): turn single policies on or off.
- [`07-profiles`](https://github.com/pragmatest-dev/testerkit/tree/main/examples/07-profiles): a similar project to download.
