# Run lifecycle

The run lifecycle is the order in which TesterKit works between your `pytest` command and the saved [run](runs.md), the results of testing one unit once. For example, instruments are connected before the first test.

A misspelled `default_station` key in the project's settings, or a power supply that can't be connected, is normally reported before the first test, not hours into the run. You can [run a test](run-a-test.md) without knowing the order.

This runs the [`07-profiles` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/07-profiles), which checks a 3.3 V supply board with [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values. Some lines are left out:

```text
$ pytest --uut-serial-number=SN001
profile:  development   (default_profile)
station:  bench_01   (default_station)
part:  buck_3v3   (the only part definition)
sequence:  rail   (from profile development)
testerkit: phase 'development'
collected 6 items
fixture:  buck_3v3_bench   (default_fixture)

sequences/rail.yaml ......                                               [100%]

============================== 6 passed in 0.78s ===============================
```

`SN001` is the serial number of the unit under test (UUT).

## Selection

TesterKit first decides what to use. The terminal shows each choice, most with the reason in brackets. The `default_` names are settings in the project's `testerkit.yaml`.

- **`profile`:** a named set of [settings for running a sequence in one situation](../profiles/profiles.md).
- **`station`:** the [file that lists a bench's instruments](../stations/stations.md).
- **`part`:** the [specification of the product](../parts/parts.md).
- **`sequence`:** the [tests to run, in order](../sequences/sequences.md).
- **`phase`:** the [stage of testing](../profiles/phases.md) the product is in.
- **`fixture`:** the [hardware that wires the unit to the instruments](../fixtures/fixtures.md), not a pytest fixture. It comes after pytest has loaded the test files, because it can depend on what the selected tests need.

## Launch questions

Next come the [policies](../profiles/policies.md), what the phase requires of a run. If one that can be judged from your files isn't met, the start is [refused](runs.md#refused-start): no test runs and no run is saved.

Then TesterKit asks for the values the phase requires and you didn't give: first your [required inputs](required-inputs.md), such as a work order, and last the serial numbers of the fixture and the unit. By default, `development` requires none.

For one unit whose part file names a driver, TesterKit connects the unit before it asks for serial numbers. If [the unit reports its own](unit-identity.md), it isn't asked for.

**An unanswered question waits.** You can also [answer it from elsewhere](answer-a-prompt.md). On build servers, which set the variable `CI`, the start is normally refused.

**A question about the part or fixture comes first.** If several fit and none is selected, TesterKit asks before it checks the policies, for a part together with the required inputs. Where nobody can answer, as with `CI` set, the start is refused. [Run selection](run-selection.md) has the rules.

## Connection

TesterKit now connects the station's instruments that the selected tests use. The others can be off. A policy can also require valid calibration.

The start is refused if connecting raises an error, or if an instrument [clearly identifies itself](../stations/instruments.md) as a different one than your files state. Instruments already connected are disconnected.

**An instrument that a test looks up with `instrument("dmm")` connects at that moment.** If that raises an error, or a policy requires calibration and the instrument's isn't valid, the step is `errored` and the run stops as `terminated`. An instrument taken as an argument is connected before the run.

## Steps

With the first test or pytest fixture, the [run starts](runs.md#run-start). From here on there is a run, even without readings. Units tested side by side get [a run each](../fixtures/sites.md). The tests are the run's [main](../sequences/steps.md), four in the example. pytest counts six items because one step runs at three input voltages.

- **After a failed step,** the next one starts by default. A failed [setup step](../sequences/setup-and-cleanup.md) is different: the main steps are skipped.
- **After an error,** such as a multimeter that stops answering, the remaining steps of a sequence don't start by default. Without a sequence, the remaining tests still run.

The sequence's cleanup steps run in both cases. The instruments are disconnected after all cleanup.

## Outcome

The run then gets one [outcome](outcomes.md), decided [by its steps or by what ended it early](runs.md#run-end). One step that ends as failed makes the run `failed`. With an error as well, it is `errored`.

## Saved run

The finished run is a file in the [data folder](../data/data-directory.md). The list of runs shows it, in the browser or from `testerkit runs`:

```text
Run ID         Started                    UUT Serial      Project              Station              Outcome    Phase
-------------------------------------------------------------------------------------------------------------------------------
a0e8210c-0382  2026-12-25T17:58:22-0700   SN001           profiles-example     Bench 01             passed     development
```

`profiles-example` is the project's name. The run also names the profile, part, sequence and fixture.

## Related pages

- [Runs](runs.md): when there is a run and what it contains.
- [Run a test](run-a-test.md): start a run and choose what runs.
- [Stop a run](stop-a-run.md): what happens when you end a run early.
