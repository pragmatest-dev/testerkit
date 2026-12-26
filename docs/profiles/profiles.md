# Profiles

A profile is a named set of settings for running a sequence in one situation. For example, the same power board test can have:

- a `lab` profile that measures the 3.3 V rail at many input voltages
- a `line` profile that measures it at a few input voltages, with tighter limits, and saves the run as production

You select the profile by name when you start the run.

## Shared tests

Without profiles, a second situation needs a second copy of the sequence, and every later change has to be made in both. A profile holds only what differs, so a change to the sequence applies to all of them. TesterKit saves the profile's name with each run, so you can look up later how a board was tested.

You don't need a profile while you run a sequence in only one way.

## Example profile

A profile starts from a [sequence](../sequences/sequences.md): the list of tests to run, in order, with their settings and limits. It names the sequence, then says what to change.

| | Sequence | with `lab` | with `line` |
|---|---|---|---|
| Input voltages | 4.5, 5.0, 5.5 V | **every 0.25 V** from 4.5 to 5.5 V | as in the sequence |
| Limits for the 3.3 V rail | 3.2 to 3.4 V | as in the sequence | **3.234 to 3.366 V** |
| Phase | not set here | `development` | **`production`** |

A board that reads 3.22 V passes with `lab` and fails with `line`. The tighter limits leave room for measurement error: a reading just inside the specification could belong to a board that is just outside it.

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

Everything it doesn't mention comes from the sequence.

## Profile settings

Put a choice in a profile when it depends on the situation:

- how much to test, such as more input voltages or a step to skip
- which limits to use
- whether to stop at the first failure
- which station and fixture it's meant for
- which phase the product is in

Other things have their own place:

- **Which tests there are, and their order,** belong in the sequence. A profile can skip a test, but it can't add one or move it.
- **Facts about the product,** such as its datasheet values, belong in the [part](../parts/parts.md).

## Profiles and phases

A [phase](phases.md) is the stage of testing the product is in, such as validation or production. A profile is how you run the tests in one situation, and it names the phase that situation belongs to.

Several profiles can name the same phase. Production tests at room temperature and at high temperature, for example, can have different limits and so different profiles, while both name `production`.

A profile chooses a phase, but it can't change the phase's [policies](policies.md). This way a phase means the same for every profile.

## Default profile

You can set a default profile for your project, and it's used whenever nobody names another. Without a default, TesterKit runs with no profile and lists the ones you could have picked. It doesn't choose one for you, even when there's only one.

The profile also names the sequence. If neither is chosen, the tests run with only what's written in the test code, so limits kept in the sequence aren't checked.

## Related pages

- [Write a profile](write-a-profile.md): write one, run with it, and see every key it can have.
- [Sequences](../sequences/sequences.md): the list of tests a profile starts from.
- [Phases](phases.md): the stages of testing a product goes through.
