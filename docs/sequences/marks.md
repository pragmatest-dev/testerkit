# Marks

A mark is a label that pytest attaches to a test, such as `slow` for a test that takes long. pytest and its plugins use marks to select tests or to change how they run. In Python it is [a line above the test](https://docs.pytest.org/en/stable/how-to/mark.html), `@pytest.mark.slow`. In a [sequence](sequences.md), `marks` puts it on a [step](steps.md).

A mark in the code applies to every step that runs the test. With `marks`, one step can have it and another not. You don't need it for TesterKit's own settings, such as `limits`, which have keys of their own.

## Step marks

In the [warm board sequence](dependencies.md#requirement), the steps `rail` and `rail_warm` run the same test. Only `rail_warm`, and the burn-in before it, are marked as slow:

```yaml
# sequences/warm_board.yaml (under steps:)
  - name: burn_in
    action: tests/bench.py::burn_in
    params: {seconds: 2}
    requires: [rail]
    marks: [{slow: []}]
  - name: rail_warm
    test: tests/test_power_board.py::test_rail
    params: {channel: 1}
    requires: [burn_in]
    marks: [{slow: []}]
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}
```

`slow` is a name chosen for this project. pytest asks you to [register such names](https://docs.pytest.org/en/stable/how-to/mark.html#registering-marks) and warns about one it doesn't know:

```ini
# pytest.ini
[pytest]
markers =
    slow: takes more than a minute
```

This command leaves out the steps with the mark:

```bash
pytest --sequence warm_board -m "not slow"
```

```text
Step Results:
   0. power_on [setup]: done
   1. rail [steps]: passed (1 measurements)
   2. input_current [steps]: passed (1 measurements)
   3. burn_in [steps]: skipped
      not selected (narrowed by -m not slow)
   4. rail_warm [steps]: skipped
      not selected (narrowed by -m not slow)
   5. power_off [cleanup]: done
```

**Mark the steps that require a slow step too.** If only `burn_in` had the mark, `rail_warm` would still be selected, and it requires `burn_in`, so both would run. [Step selection](step-selection.md#required-steps) has the rule.

## Mark arguments

`marks` is a list. Each entry is one mark, with its arguments as the value:

| In the file | In Python |
|---|---|
| `slow: []` | `@pytest.mark.slow` |
| `bench: [rack_2]` | `@pytest.mark.bench("rack_2")` |
| `flaky: {reruns: 3}` | `@pytest.mark.flaky(reruns=3)` |

`bench` is an example name. A name alone, as in `marks: [slow]`, is an error.

## Allowed marks

A step with `test` or `action` can have marks. A `prompt` or `sequence` step can't. Any mark is allowed except these, which are errors:

| Mark | Use instead |
|---|---|
| `testerkit_limits` and the other `testerkit_` marks, which state TesterKit settings in Python | the key without `testerkit_`, such as `limits` |
| `skip` | [`skip`](skips.md) |
| `parametrize` | [`sweeps`](../tests/sweeps.md) |
| `timeout` | [`timeout_seconds`](timeouts.md) |
| `usefixtures` | `@pytest.mark.usefixtures(...)` on the test |

`usefixtures` can't work from a file, because pytest picks a test's fixtures before the file's marks apply. `skipif` works, but the saved run [doesn't show its reason](skips.md#pytest-skips).

`testerkit validate` finds these errors without a run (the path is shortened):

```text
sequences/warm_board.yaml: steps.0.marks: `timeout` cannot go in `marks:`
  Fix: use `timeout_seconds:` (TesterKit stops the step itself)
```

`steps.0` is the first step in the list.

## Sequence marks

`marks` at the top of the file applies to the tests and actions in `setup`, `steps` and `cleanup`. It doesn't reach into a [called sequence](called-sequences.md), which has its own.

A later place replaces the whole list of an earlier one: the step replaces the top of the sequence, and the step's entry in a [profile](../profiles/profiles.md) replaces both. `marks: []` leaves the step with no marks from a file.

## Mark precedence

Marks from a file are added to those in the code. If both have the same mark, the file's comes first, and a plugin that reads only the closest one uses the file's arguments. For example, the plugin [pytest-rerunfailures](https://github.com/pytest-dev/pytest-rerunfailures) reads `flaky` and repeats a test that didn't pass. With `@pytest.mark.flaky(reruns=1)` on the test and `flaky: {reruns: 3}` on the step, the test is repeated up to three times. For repeats in a sequence, use [`retry`](../tests/retries.md) instead.

**A file can't take away a mark that is in the code.** If the test has `@pytest.mark.slow`, `-m slow` selects its step even with `marks: []`.

## Related pages

- [Step selection](step-selection.md): the other ways to run some of the steps.
- [Setting precedence](../configuration/setting-precedence.md): which place applies for the other settings.
- [Sequence file](../reference/sequence-file.md): every key of a step.
- [A plain pytest test](../get-started/tutorial/plain-test.md): what pytest does without TesterKit.
