# Profiles

A profile is a named set of settings for running a [sequence](../sequences/sequences.md), an ordered list of tests, in one situation. For example, the sequence for a power board can have:

- a `lab` profile that measures the 3.3 V rail at many input voltages
- a `line` profile that measures it at a few input voltages, with tighter limits, and saves the run as production, which is its [phase](phases.md): the stage of testing the product is in

You select the profile by name when you start the run.

## Shared tests

Without profiles, a second situation can need a second copy of the sequence, and every later change then has to be made in both. A profile holds only what differs, so a change to the sequence applies to all of them, except where a profile sets its own value. TesterKit saves the profile's name with each run, so you can look up later how a board was tested.

You don't need a profile while you run a sequence in only one way.

## Example profile

A profile names a sequence, which holds the tests with their settings and limits, then says what to change.

| | Sequence | with `lab` | with `line` |
|---|---|---|---|
| Input voltages | 4.5, 5.0, 5.5 V | **every 0.25 V** from 4.5 to 5.5 V | as in the sequence |
| Limits for the 3.3 V rail | 3.2 to 3.4 V | as in the sequence | **3.234 to 3.366 V** |
| Phase | a sequence can't set it | `development` | **`production`** |

A board that reads 3.22 V passes with `lab` and fails with `line`. The tighter limits leave room for measurement error: a reading just inside 3.2 to 3.4 V could belong to a board that is just outside.

This is the whole `line` profile:

```yaml
# profiles/line.yaml
description: Production line
sequence: power_board
test_phase: production
steps:
  rail:
    limits:
      v_rail: {low: 3.234, high: 3.366, unit: V}
```

`power_board` is the sequence, in `sequences/power_board.yaml`. Each entry in a sequence is a step, and `rail` is the step that tests the 3.3 V rail. `v_rail` is the reading that the limits judge.

Everything the profile doesn't mention comes from the sequence. A limit is replaced whole, so write both ends: with only `low`, there is no upper limit.

A profile can also set limits for tests that run [without a sequence](write-a-profile.md#profiles-without-sequences).

## Profile settings

Put a choice in a profile when it depends on the situation:

- how much to test, such as more input voltages or a step to skip
- which limits to use
- whether to stop at the first failure
- which [stations](../stations/stations.md) it may run on: on any other, the run doesn't start
- which [fixture](../fixtures/fixtures.md) it uses
- which phase the product is in

Other things have their own place:

- **Which tests there are, and their order,** belong in the sequence. A profile can skip a step, but it can't add one or move it.
- **Facts about the product,** such as its datasheet values, belong in the [part](../parts/parts.md).

## Profiles and phases

A [phase](phases.md) is the stage of testing the product is in, such as validation or production. A profile is how you run the tests in one situation, and it can name the phase that situation belongs to.

Several profiles can name the same phase. Production tests at room temperature and at high temperature, for example, can have different limits and so different profiles, while both name `production`.

A profile chooses a phase, but it can't change the phase's [policies](policies.md), which are what the phase requires of every run. This way a phase means the same for every profile.

## Default profile

You can set a default profile for your project, with `default_profile` in [`testerkit.yaml`](../reference/project-file.md), the project's settings file. The environment variable `TESTERKIT_TEST_PROFILE` overrides that default. Use `--test-profile` to name a profile or `--no-test-profile` to skip both defaults. Without a default or an explicit choice, TesterKit runs with no profile and, at the start of its output, lists the ones you could have picked. It doesn't choose one for you, even when there's only one.

Without a profile, you can still choose a sequence when you start the run, or set a default one for the project. With neither a profile nor a sequence, the tests run with only what's written in the test code, so limits kept in the sequence aren't checked.

## Related pages

- [Write a profile](write-a-profile.md): write one, change its steps and run with it.
- [Sequences](../sequences/sequences.md): the list of tests a profile starts from.
- [Phases](phases.md): the stages of testing a product goes through.
