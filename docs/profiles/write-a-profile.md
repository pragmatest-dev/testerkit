# Write a profile

You'll write a [profile](profiles.md) for a [sequence](../sequences/sequences.md), change some of its steps, allow it on one bench only and run it. The examples use a power board with a 3.3 V rail.

## Profile file

A profile is a YAML file in the `profiles/` folder. The file name without `.yaml` is its name, so this one is `lab`:

```yaml
# profiles/lab.yaml
description: Lab bench
sequence: power_board
test_phase: development
```

`power_board` is the sequence in `sequences/power_board.yaml`. `test_phase` is the [phase](phases.md) the runs are saved in. To change what it requires, [list it](set-up-a-phase.md) in `testerkit.yaml`.

So far the profile runs the sequence as it is.

## Step overrides

An override changes a setting of one step, for this profile only. This is the sequence:

```yaml
# sequences/power_board.yaml
steps:
  - name: rail
    test: tests/test_power_board.py::test_rail
    sweeps:
      - {vin: [4.5, 5.0, 5.5]}
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}
  - name: input_current
    test: tests/test_power_board.py::test_input_current
    limits:
      i_in: {low: 0.03, high: 0.06, unit: A}
```

Add `steps:` to the profile. Under it, write the step's name, then only what differs. Here `rail` gets more input voltages, and `input_current` is skipped with a reason:

```yaml
# profiles/lab.yaml (under steps:)
steps:
  rail:
    sweeps:
      - {vin: [4.5, 4.75, 5.0, 5.25, 5.5]}
  input_current:
    skip: measured by hand
```

What you write is combined with the step like this:

| In the profile | Effect on the step |
|---|---|
| `limits`, `params`, `prompts`, `auto_answers`, `roles` | an entry replaces the one with the same name whole; the others stay |
| `skip` | `true` or a reason skips the step; `false` runs one that the sequence skips |
| any other setting, such as `sweeps`, `retry` or `mocks` | replaces the step's setting whole |

`name: null` under `params`, `prompts` or `roles` takes that entry of the step away, so the test's own value applies; under `limits` it records the reading without judging it. See [Setting removal](../configuration/setting-precedence.md#setting-removal).

So if a step sweeps input voltage and load, and the profile's `sweeps` has only input voltage, the load is no longer swept. A limit works the same way: with only `low` for `v_rail`, there is no upper limit.

The [profile file reference](../reference/profile-file.md) explains each of these settings.

A step inside a [called sequence](../sequences/called-sequences.md) is written `call/step`, with the name of the calling step first.

If you write a name the sequence doesn't have, such as `rial`, no test runs. The message lists the names you can use:

```text
steps.rial: profile 'lab': `steps.rial` matches no step of sequence 'power_board' (stopped at the top)
  Fix: use one of: input_current, rail; a step inside a call is `call/step`
```

A mistake in a setting that the profile states stops the run, and the message names the profile's file and key, here for a sweep of a name the test doesn't have:

```text
profiles/lab.yaml: steps.rail.sweeps.vinn: step 'rail': `tests/test_power_board.py::test_rail` has no argument `vinn`
  Fix: use one of its arguments: vin, verify, or take the `vectors` fixture to walk the sweeps yourself
```

A mistake in the sequence itself names the sequence's file.

## Allowed stations

If the settings only suit certain benches, add a list of their [stations](../stations/stations.md):

```yaml
# profiles/lab.yaml (under stations:)
stations: [bench]
```

`bench` is the station in `stations/bench.yaml`. The list doesn't choose a station; it only checks the one the run uses. Without the list, any station is allowed. On another station, the run doesn't start:

```bash
pytest -v --test-profile lab --station-definition bench_2
```

```text
ERROR: stations: station 'bench_2' is not in the `stations:` list of the profile: ['bench']
  Fix: choose one of those stations (--station-definition <id>), or add 'bench_2' to the profile's `stations:`
```

A station file that takes its settings from a listed station, with `base:`, is allowed too.

## Profile run

Name the profile when you start pytest:

```bash
pytest -v --test-profile lab
```

```text
profile:  lab   (--test-profile)
station:  bench   (default_station)
sequence:  power_board   (from profile lab)
testerkit: phase 'development'

sequences/power_board.yaml::rail[vin=4.5] PASSED                         [ 16%]
sequences/power_board.yaml::rail[vin=4.75] PASSED                        [ 33%]
sequences/power_board.yaml::rail[vin=5.0] PASSED                         [ 50%]
sequences/power_board.yaml::rail[vin=5.25] PASSED                        [ 66%]
sequences/power_board.yaml::rail[vin=5.5] PASSED                         [ 83%]
sequences/power_board.yaml::input_current SKIPPED (skipped by profil...) [100%]

testerkit: phase 'development'
5 passed, 1 skipped in 0.27s
```

The start of the output says which profile was used and where the choice came from. `default_station` is the station set in `testerkit.yaml` for runs that don't name one. A name that matches no file is refused:

```text
ERROR: Unknown --test-profile='lap'; known profiles: lab, line
```

To use a profile whenever you don't name one, make it the [default profile](profiles.md#default-profile).

## Profile inspection

You can check a profile without running a test. `testerkit validate` finds unknown keys, and lays the profile over its sequence to find what would stop a run of it, such as a sweep of a name the test doesn't have. See [Profile checks](../configuration/validation.md#profile-checks). Under a profile that passed, it lists the vectors of each swept step:

```bash
testerkit validate profiles/lab.yaml
```

```text
profiles/lab.yaml passed
  rail: vin(5) = [4.5, 4.75, 5.0, 5.25, 5.5]
  rail: 5 vectors = vin(5)

1 passed, 0 failed
```

`testerkit profile list` shows each profile with its phase, its sequence and the number of steps it changes:

```text
lab  phase=development  sequence=power_board  steps=2
line  phase=production  sequence=power_board  steps=1
```

`testerkit profile show lab` prints the profile. Add `--json` to see each step's limits too, and whether they come from the sequence or the profile.

## Profiles without sequences

If you run test functions directly, without a sequence, leave `sequence` out and use the names of the test functions:

```yaml
# profiles/rail_only.yaml
description: Rail limits without a sequence
steps:
  test_rail:
    limits:
      v_rail: {low: 3.234, high: 3.366, unit: V}
```

Tests you don't name run as they're written. If two tests have the same name, use the full pytest name, such as `tests/test_power_board.py::test_rail`. Settings that only a sequence has, such as `params` and `requires`, are refused under `steps:`.

`on_fail`, `on_error` and `timeout_seconds` at the top of a profile need a sequence too. The sequence may come from the profile, from `--sequence` or from the project's `default_sequence`. A run that has none stops before the first test:

```text
ERROR: profiles/quick.yaml: `on_fail` needs a sequence, and this run has none
  Fix: add `sequence:` to the profile, or remove `on_fail` and run `pytest -x`
```

`testerkit validate` warns about such a profile.

The project's default sequence isn't used with such a profile, and naming one with `--sequence` is an error. With a profile that has a `sequence`, naming a different one is an error too.

## Special cases

- **A misspelled reading name gives a warning after the step, not before the run.** With `v_rial` under `limits`, `v_rail` keeps the sequence's limit, and `pytest` says that the [limit was not used](../limits/set-a-limit.md#unused-limit).
- **A profile's limit replaces one in the test code,** also a `limit=` in a `verify` call. See [Setting precedence](../configuration/setting-precedence.md).
- **A value under `params` replaces a sweep of the same name.** With `params: {vin: 5.0}`, `rail` runs once, at 5 V.
- **Skipping a step also skips the steps that require it.** See [Skips](../sequences/skips.md).

## Related pages

- [Set up a phase](set-up-a-phase.md): declare the phase that a profile names.
- [Production setup](production-setup.md): prepare a profile and a bench for production.
- [Profile file](../reference/profile-file.md): every key, with its type and default.
