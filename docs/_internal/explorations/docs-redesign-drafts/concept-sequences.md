# Sequences

A sequence is an ordered list of the steps a test run goes through. Say you test a power board by hand. You would:

1. turn on the supply
2. measure the 3.3 V rail
3. measure the input current
4. look whether the LED is green
5. turn off the supply

A sequence is that list, written in a file. TesterKit goes through it in order and records how each step ended.

## Repeatable tests

A list in somebody's head changes from day to day. One person skips the LED on a busy afternoon. Another measures the current before the rail has settled. Later a customer returns a board, and you can't say what was checked before it shipped.

With a sequence, every board gets the same steps in the same order, whoever runs the test. If a step didn't run, the results say so. When two boards give different readings, you know it isn't because they were tested differently.

## Setup, steps, cleanup

Getting the bench ready and making it safe again are not part of judging the board, and they have to behave differently when something goes wrong. So a sequence is split into parts, which run in this order:

- **`setup`** gets the bench ready: turn on the supply, check that the right fixture is in place. If a setup step goes wrong, none of the `steps` run. A rail measured with the supply off tells you nothing about the board.
- **`steps`** tests the unit. This is where the measurements, limits and questions go.
- **`cleanup`** leaves the bench safe: turn off the supply, open the relays. It runs however the rest ended: after a pass, a failure, an error, or when somebody stops the run. If one cleanup step goes wrong, the others still run.

Here is the power board:

```yaml
# sequences/power_board.yaml
setup:
  - name: power_on
    action: tests/test_power_board.py::test_power_on
steps:
  - name: rail
    test: tests/test_power_board.py::test_rail
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}
  - name: input_current
    test: tests/test_power_board.py::test_input_current
    limits:
      i_in: {high: 0.3, unit: A}
  - name: led
    prompt:
      message: Is the LED green?
      prompt_type: confirm
cleanup:
  - name: power_off
    action: tests/test_power_board.py::test_power_off
```

If turning off the supply were just the last entry under `steps`, an error halfway through would leave the board powered while the operator reaches in to remove it. In `cleanup`, it runs anyway.

Cleanup can't run if the PC loses power or the program is killed. Don't rely on it where someone could get hurt; use a hardware interlock.

Leave out `setup` and `cleanup` until your bench needs them.

## Step types

A run is split into steps so that a bad result points to one thing. "The board failed" sends you looking everywhere; "`input_current` failed" tells you where to start.

Each step does one thing, and any part can hold any type:

- **A test** measures something and judges it, such as the rail voltage.
- **An action** does something without judging, such as turning on the supply.
- **A prompt** asks the operator, such as whether the LED is green.
- **A call** runs another sequence, with its own setup and cleanup. If every product needs the same power-up check, you write it once and call it from each product's sequence.

## Tests and limits

Limits change more often than the way you measure, and often the person who decides them doesn't write Python. So the two are kept apart: the test, a Python function, knows **how** to measure the rail. The sequence knows **when** to do it and **which limits** apply.

Somebody can then change a limit without touching the code, and the change is easy to review. You can also use one test many times. A board with a 3.3 V and a 5 V rail needs one rail test, listed as two steps with different limits.

## Failures and errors

When a step doesn't pass, what happens next depends on why:

- **The step failed:** the rail reads 3.0 V, outside its limits. The run goes on to the next step, so you learn everything that's wrong with the board in one run.
- **The step errored:** the meter didn't answer, so there's no reading. The run stops, because the next readings might not be trustworthy either.

You can change both. For instance, you might stop at the first failure if carrying on could damage the board. A step can also require an earlier one: if the rail failed, there may be no point in measuring what it powers, so that step is skipped.

Every step is in the results, including those that were skipped or never started, with the reason.

## Sequences and profiles

A sequence describes the test of a product. A [profile](profiles.md) describes one situation you run it in, such as the lab or the production line, and changes only what's different there. Begin with a sequence, and add a profile when you need the same steps with other settings.

## Default sequence

You name the sequence when you start a run, or a profile names it. You can also set a default for the project.

If nothing names one, TesterKit runs every test it finds, without a sequence. The limits, prompts and cleanup in the sequence file aren't used. That's fine while you're writing your first tests, before you have a sequence.

## Related pages

- [Write a sequence](../../how-to/execution/sequences.md): create one, run it, and run part of it.
- [Profiles](profiles.md): the same sequence in different situations.
- [Outcomes](outcomes.md): what passed, failed, errored and skipped mean.
