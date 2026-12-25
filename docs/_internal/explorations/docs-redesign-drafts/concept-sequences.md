<!-- WAITS for Y259: `main:` beside setup and cleanup. Do not merge before it is built. -->

# Sequences

A sequence is an ordered list of steps for one test run, written in a YAML file. Each step says what to run and with which settings: limits, input values, retries.

## Sequences and pytest

pytest already collects the test functions in your files and runs them. For a few tests with their limits in the code, that's enough, and you don't need a sequence.

A sequence adds what a collection of test functions doesn't have:

- **An order you choose.** It's written in the file, so it doesn't depend on how the test files are named or arranged.
- **Dependencies between steps.** A step can require an earlier one. If that one didn't pass, the step is skipped. If you run the step alone, the one it requires runs first.
- **Reuse of a test.** Tests are independent functions that any product's sequence can use. The same test can also be several steps of one sequence, for example once per rail, each with its own limits and input values.
- **Steps that aren't tests:** questions for the operator, actions such as turning on a supply, and other sequences.
- **Setup and cleanup for the whole run,** with their results recorded.
- **A complete record.** Steps that were left out or never reached appear in the results, with the reason.
- **A base for profiles.** A [profile](profiles.md) changes the settings of a sequence's steps by name.

Order and settings can be reviewed and changed in the sequence file, without reading or editing the test code.

## Setup, main, cleanup

A sequence can have three lists of steps. `setup` runs first, then `main`, then `cleanup`:

```yaml
# sequences/power_board.yaml
setup:
  - name: power_on
    action: tests/test_power_board.py::test_power_on
main:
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

They are separate lists because a failure has a different effect in each:

| List | Used for | If a step in it fails or errors |
|---|---|---|
| `setup` | What the tests rely on, such as power | The rest of `setup` and all of `main` are skipped. `cleanup` runs. |
| `main` | Testing the unit | See [Failures and errors](#failures-and-errors). `cleanup` runs. |
| `cleanup` | Returning the bench to a safe state | The remaining cleanup steps still run. |

Cleanup also runs when the run is stopped. If `power_off` were the last entry in `main`, an error in `rail` would end the run before it, and the supply would stay on.

A [pytest fixture](https://docs.pytest.org/en/stable/how-to/fixtures.html#yield-fixtures-recommended) can also set up and clean up. Use a fixture for what one test needs, and these lists for what the whole sequence needs. Setup and cleanup steps are visible in the sequence file and have their own results; a fixture's code is not, and does not.

Cleanup does not run if the program is killed or the PC loses power. It doesn't replace a hardware interlock.

`steps` is another word for `main`. The examples in these docs use `steps` for a sequence that has no setup or cleanup.

## Step types

| Type | What it does | Example |
|---|---|---|
| `test` | Runs a test function that measures and judges | `rail` |
| `action` | Runs a function that does something without judging | `power_on` |
| `prompt` | Asks the operator and records the answer | `led` |
| `sequence` | Runs another sequence, with its own setup and cleanup | a power-up check used by several products |

All of them can be used in every list.

## Failures and errors

- **A step fails** when a reading is outside its limits. The reading is a valid result, and the next ones are still useful, so the run continues.
- **A step errors** when no verdict is possible, for example when an instrument doesn't reply. The state of the bench is then unknown, so the run stops.

These are the defaults. `on_fail` and `on_error` change them, for one step or for the whole sequence.

## Default sequence

A run uses the sequence you name, the one its profile names, or the project's default. With none of these, pytest runs the tests it collects, and nothing in the sequence files applies: no limits, prompts or cleanup from there.

## Related pages

- [Write a sequence](../../how-to/execution/sequences.md): create one, run it, and run part of it.
- [Profiles](profiles.md): change a sequence's settings for one situation.
- [Outcomes](outcomes.md): what passed, failed, errored and skipped mean.
