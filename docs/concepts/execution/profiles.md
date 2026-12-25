# Profiles

A profile is a named set of choices for running your tests in one situation. Say you test the same power board in different places:

- **In the lab,** you want to learn how the 3.3 V rail behaves. You measure it at many input voltages, and it doesn't matter if that takes an hour.
- **On the production line,** you want to know whether this board is good. You measure it at a few input voltages, against tighter limits, and the next board is waiting.

The tests are the same. Only the choices differ. You write them down once, as a profile called `lab` and a profile called `line`. Whoever starts the test picks a name, and doesn't have to remember the settings.

## Why not copy the tests?

You could keep one set of tests for the lab and another for the line. Then somebody fixes a mistake in one and forgets the other. A month later the lab passes a board that the line failed, and you can't tell whether the board or the test is different.

With profiles there's one set of tests, and each profile holds only what's different.

## What a profile changes

A profile starts from a [sequence](sequences.md): the list of tests to run, in order, with their settings and limits. It names the sequence, then says what to change.

| | Sequence | with `lab` | with `line` |
|---|---|---|---|
| Input voltages | 4.5, 5.0, 5.5 V | **every 0.25 V** from 4.5 to 5.5 V | as in the sequence |
| Limits for the 3.3 V rail | 3.2 to 3.4 V | as in the sequence | **3.234 to 3.366 V** |
| Phase | not set here | `development` | **`production`** |

So a board that reads 3.22 V passes in the lab and fails on the line. The line is stricter because no meter is perfect: a board that reads just inside the real limit could be just outside it.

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

Everything it doesn't mention comes from the sequence. When you fix something there, the lab and the line both get the fix.

## What belongs in a profile

Put a choice in a profile when it depends on the situation:

- how much to test, such as more input voltages or a step to skip
- which limits to use
- whether to stop at the first failure
- which station and fixture it's meant for
- which phase the product is in

Other things have their own place:

- **Which tests there are, and their order,** belong in the sequence. A profile can skip a test, but it can't add one or move it.
- **Facts about the product,** such as its datasheet values, belong in the [part](../configuration/parts.md).

## A profile isn't a phase

The two are easy to mix up. A [phase](phases.md) is the stage of testing the product is in, such as validation or production. A profile is how you run the tests in one situation, and it names the phase that situation belongs to.

One phase can have several profiles. Say you test some production boards at room temperature and others in an oven. The limits differ, so each has its own profile. Both boards are in production, so both profiles name the phase `production`, and one yield figure covers them both.

A profile chooses a phase, but it can't change the phase's [policies](policies.md). Otherwise somebody could write a profile that skips the serial number, and its runs would still be saved as production.

## When nobody picks one

You can set a default profile for your project, and it's used whenever nobody names another. Without a default, TesterKit runs with no profile and lists the ones you could have picked. It doesn't choose one for you, even when there's only one.

Remember that the profile is also what names the sequence. If neither is chosen, the tests run with only what's written in the test code, so limits kept in the sequence aren't checked. Set a default if people often start tests without naming anything.

TesterKit saves the profile's name with each run, so you can look up later how a board was tested.

You don't need a profile to begin. Add the first one when you want to run the same tests in a second way.

## Next

- [Set up a profile](../../how-to/execution/profiles.md): write one, run with it, and see every key it can have.
- [Sequences](sequences.md): the list of tests a profile starts from.
- [Phases](phases.md): the stages of testing a product goes through.
