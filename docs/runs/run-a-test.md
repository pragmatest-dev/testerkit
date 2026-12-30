# Run a test

You start a [run](runs.md) from the command line and choose what it uses. You need a project with tests. The commands here are for the [`07-profiles` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/07-profiles), whose instruments are [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values. In a project with real instruments, the same commands control them.

## Command

Start in the project folder, the one with `testerkit.yaml`. Some lines are left out here and below:

```text
$ pytest --uut-serial-number=SN001
profile:  development   (default_profile)
station:  bench_01   (default_station)
part:  buck_3v3   (the only part definition)
sequence:  rail   (from profile development)
testerkit: phase 'development'
collected 6 items
fixture:  buck_3v3_bench   (default_fixture)

sequences/rail.yaml ......                                                       [100%]

================================== 6 passed in 1.70s ===================================
```

What you don't name comes from the defaults in `testerkit.yaml`, or is the only file of its kind. [Run selection](run-selection.md) has the full order.

You can also start `pytest` in a folder inside the project, such as `tests/`. The run uses the same `testerkit.yaml`, profiles, station and data folder. A path you type on the command line starts from the folder you are in.

## Sequence and profile

A [sequence](../sequences/sequences.md) lists the tests in order, and a [profile](../profiles/profiles.md) changes its settings for one situation. This uses the limits of the `production` profile:

```text
$ pytest --uut-serial-number=SN001 --test-profile=production --test-phase=development
profile:  production   (--test-profile)
sequence:  rail   (from profile production)
testerkit: phase 'development'
```

Without `--test-phase=development`, the run would be in the profile's own [phase](../profiles/phases.md), the stage of testing the product is in. That phase, `production`, refuses a start with mock instruments.

| Option | Effect |
|---|---|
| `--test-profile=production` | uses this profile |
| `--sequence=rail` | uses this sequence; refused if the profile names another one |
| `--no-test-profile` | ignores `TESTERKIT_TEST_PROFILE` and the project's `default_profile` for this run |
| `--no-sequence` | ignores the default sequence for this run; refused if the profile names one |

With both `--no-` options, pytest runs the test functions by themselves, without the sequence's values. Here that is the input voltage `vin`:

```text
E       fixture 'vin' not found
```

Here `fixture` is pytest's word for a value that a test function takes as an argument. The wiring file in the next section has the same name.

## Station and fixture

The [station](../stations/stations.md) is the file that lists the bench's instruments, and the [fixture](../fixtures/fixtures.md) is the file that says how the unit is wired to them. To name them:

```bash
pytest --uut-serial-number=SN001 --station-definition=bench_01 --fixture-definition=buck_3v3_bench
```

A name without a file stops the start and lists the files there are:

```text
ERROR: --station-definition: --station-definition 'bench_9' matches no station definition (found: bench_01)
  Fix: name an existing station definition, or add stations/bench_9.yaml
```

## Unit

`--uut-serial-number` records which unit you tested. In `development` you can leave it out; other phases ask for it by default. If the project describes several products, add `--uut-part-number` and, for several revisions, `--uut-revision`. [Unit identity](unit-identity.md) has the details.

## Partial sequence

To run only some steps, use pytest's own [ways to select tests](https://docs.pytest.org/en/stable/how-to/usage.html#specifying-which-tests-to-run):

| Command | Runs |
|---|---|
| `pytest sequences/rail.yaml::idle_current` | one step |
| `pytest tests/test_rail.py::test_rail_within_spec` | the steps that use this test |
| `pytest -k within` | the steps that match `within` |
| `pytest --lf` | the steps that failed when they last ran; of a step with a [sweep](../tests/sweeps.md), the vectors that failed |
| `pytest --co -q` | nothing: it lists the steps |

The steps keep their limits. Setup and cleanup steps run too, and so do steps that a selected one [requires](../sequences/dependencies.md).

- **An undeclared dependency isn't noticed.** If an ordinary step switches the supply on for the next one, the next one alone measures an unpowered unit.
- **Phases other than `development` refuse a start with steps left out,** unless you turn off their [policy](../profiles/policies.md) `require_all_steps`.

## Session header

The lines before the first test name the profile, station, part, sequence and fixture in use, with the reason in brackets. For a partial sequence they also say what limited it:

```text
sequence:  rail   (from profile development, narrowed by sequences/rail.yaml::idle_current)
```

If nothing of a kind was chosen, its line is missing.

## Related pages

- [Step selection](../sequences/step-selection.md): how paths and names choose steps.
- [pytest options](../reference/pytest-options.md): every option TesterKit adds.
- [Launch](../operator-ui/launch.md): start a run in the browser.
