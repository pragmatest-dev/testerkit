# Run tests

You type `pytest`, and TesterKit has to decide which steps, on which bench, for which unit. This page shows how it decides and how you change it. If you start tests from the screens, read [Launch a test](launch-a-test.md) instead.

> **Draft note, remove before publishing.** Checked on main `e48fa091`, run 2026-12-23. Outputs are trimmed to the lines that matter.

## Read the first lines

```bash
pytest -v --uut-serial PB-0001
```

```text
testerkit: no profile (available: line — use --test-profile <name>)
station:  bench_1   (the only station definition)
sequence:  power_board   (default_sequence)
collecting ... collected 5 items

sequences/power_board.yaml::output_voltage[vin=4.5] PASSED               [ 20%]
sequences/power_board.yaml::output_voltage[vin=5.0] PASSED               [ 40%]
sequences/power_board.yaml::output_voltage[vin=5.5] PASSED               [ 60%]
sequences/power_board.yaml::input_current PASSED                         [ 80%]
sequences/power_board.yaml::power_off PASSED                             [100%]
5 passed in 3.60s
```

Each choice has its reason in brackets. When a run does something you didn't expect, look here first.

## How each file is picked

| | You name it | Otherwise |
|---|---|---|
| Station | `--station bench_1` | The file that names this PC's hostname, then `default_station`, then the only file in `stations/` |
| Sequence | `--sequence power_board` | The profile's sequence, then `default_sequence`, then none |
| Profile | `--test-profile line` | `default_profile`, then none |
| Part | `--uut-part-number PB-100` | The only file in `parts/` |
| Test fixture | `--fixture nest_a` | The profile's, then `default_fixture`, then the only one that fits |

The defaults go in `testerkit.yaml`:

```yaml
# testerkit.yaml
name: power_board
default_station: bench_1
default_sequence: power_board
```

TesterKit doesn't guess between two files, because a wrong bench or a wrong part gives wrong results. Add a second station and a plain `pytest` stops before anything is switched on:

```text
ERROR: station: 2 station definitions found (bench_1, bench_2) and nothing selects one
  Fix: pass --station <id>, or set default_station in testerkit.yaml
```

Parts do the same; see [Several products on one bench](several-products-on-one-bench.md). A sequence is different: TesterKit never picks one on its own, even if there is only one. Without a sequence, pytest runs your tests the plain way:

```text
Running without a sequence. Available: led_check, power_board — use pytest --sequence <name>
```

## Run only some steps

While you debug, you rarely want the whole sequence. This is for `development`: a production run with steps left out [doesn't start](../fundamentals/phases.md#the-rules-you-can-change). These are pytest's own [ways to select tests](https://docs.pytest.org/en/stable/how-to/usage.html#specifying-which-tests-to-run):

| Command | Runs |
|---|---|
| `pytest sequences/power_board.yaml::input_current` | One step |
| `pytest tests/test_power_board.py` | Every step whose test is in that file |
| `pytest -k input` | Every step with `input` in its name |
| `pytest --co -q` | Nothing. It lists what would run |

There is one difference from plain pytest. With a sequence, a path **narrows the sequence** and keeps its limits and sweeps:

```text
sequence:  power_board   (default_sequence, narrowed by tests/test_power_board.py)
```

To run a test on its own, outside the sequence, add `--no-sequence`. Values the sequence supplied are then missing. Here `vin` came from its sweep:

```text
tests/test_power_board.py::test_output_voltage ERROR
E       fixture 'vin' not found
```

## Good to know

- **Skipped steps don't prepare the bench.** Setup and cleanup steps still belong to the run, but if `input_current` relies on an earlier test to turn the supply on, it reads 0 A alone. Put such work in [setup](../build-tests/order-dependencies-and-stopping.md).
- **Part of a sequence [isn't a full test](../fundamentals/how-far-to-trust-a-result.md#a-pass-covers-only-what-was-tested).** Leave the filters out when the result decides whether a unit ships.
- **Give the serial number.** In `development`, a run without `--uut-serial` is saved with none. In any other phase you are asked for it.
- **A wrong name stops the run** and lists the names that exist: `--sequence 'nope' matches no sequence (available: led_check, power_board)`.

All options are in the [command line reference](../reference/cli.md) and [pytest reference](../reference/pytest/index.md).

OPEN: question 1. If a path names every test of a sequence, do its prompt steps still run?
