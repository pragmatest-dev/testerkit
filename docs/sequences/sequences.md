# Sequences

A sequence is an ordered list of steps for one test run, written in a YAML file in the project's `sequences/` folder. For example: turn the supply on, check two rails, turn the supply off. A step says what to run and with which settings, such as limits.

A test says how to measure. The sequence holds the settings of each use, so the same test can check two rails with two limits.

For a few tests with limits in the code, you don't need one.

## Sequences and pytest

pytest already [finds the test functions](../tests/tests.md) in your files and runs them. A sequence adds:

- **An order you write down.** It doesn't depend on the names or places of the test files.
- **Settings for each step.** They can change without an edit to the test code.
- **Steps that aren't tests,** such as an action or a question to the operator.
- **Setup and cleanup for the whole run,** with their own results.
- **A record of every step.** A step that was left out or never reached is in the results, with the reason.
- **Names for profiles.** A [profile](../profiles/profiles.md) can change the settings of a step by its name.

## Setup, steps, cleanup

A sequence can have three lists. `setup` runs first, then `steps`, then `cleanup`. `main` means the same as `steps`: write `steps` when it is the only list, and `main` beside `setup` or `cleanup`. A file with both is refused. The results name the list `main` either way:

```yaml
# sequences/power_board.yaml
setup:
  - name: connect_uut
    prompt: "Connect the board, then press Continue."
  - name: power_on
    action: tests/bench.py::power_on
    params: {vin: 12.0}

steps:
  - name: rail_3v3
    test: tests/test_power_board.py::test_rail
    params: {channel: 1}
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}
  - name: rail_5v
    description: 5 V rail, for the USB port
    test: tests/test_power_board.py::test_rail
    params: {channel: 2}
    limits:
      v_rail: {low: 4.9, high: 5.1, unit: V}

cleanup:
  - name: power_off
    action: tests/bench.py::power_off
```

- `test_rail` is a test in your project. It measures one channel of a multimeter and judges the reading as `v_rail`.
- `power_on` and `power_off` are functions in your project that switch the supply. [Actions](actions.md) shows them. **On a real bench, `power_on` powers the board.**
- `params` gives values to arguments, such as the supply voltage `vin` and the multimeter's `channel`. `limits` holds the range for `v_rail`.

`setup` holds what the tests rely on, such as power. If one of its steps goes wrong, `steps` is skipped. `cleanup` leaves the unit and the bench safe. It also runs after a failure, an error or a stop with Ctrl-C.

**Cleanup does not run if the program is killed or the PC loses power.** It doesn't replace a hardware interlock.

`setup` and `cleanup` are optional. [Setup and cleanup](setup-and-cleanup.md) says what a failure does in each list.

## Step types

| Key | What the step does | Example above |
|---|---|---|
| `test` | runs a test, which judges | `rail_3v3` |
| `action` | runs a function that isn't meant to judge | `power_on` |
| `prompt` | asks the operator | `connect_uut` |
| `sequence` | runs [another sequence](called-sequences.md) | |

Each list can hold all of them. [Steps](steps.md) describes what a step can state.

## Failures and errors

- **A step fails** when, for example, a reading is outside its limit. By default, the run goes on with the next step.
- **A step errors** when something else breaks, such as an instrument that doesn't reply. By default, the run stops, and cleanup runs.

After an error in `rail_3v3`, the saved run shows:

```text
Step Results:
   0. connect_uut [setup]: done
      observed connect_uut=True
   1. power_on [setup]: done
   2. rail_3v3 [main]: errored
      OSError: simulated VISA timeout
   3. rail_5v [main]: never_ran
      not started: run stopped after `rail_3v3` errored (on_error: stop)
   4. power_off [cleanup]: done
```

`observed` is the operator's answer to the prompt.

`on_fail` and `on_error` change this, for one step or the whole sequence. [Failures and errors](failures-and-errors.md) shows how.

## Parts a sequence is for

A sequence can list the [parts](../parts/parts.md) it is for, by file name, as a [fixture](../fixtures/fixtures.md) does:

```yaml
# sequences/sensor_test.yaml
parts: [sensor]
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
```

With another part, the run stops before it connects an instrument:

```text
ERROR: parts: part 'other' is not in the `parts:` list of sequence 'sensor_test': ['sensor']
  Fix: add 'other' to the sequence's `parts:`, or choose another sequence
```

- Left out, any part is allowed. An empty list is an error.
- A part that builds on a listed one with `base:` is allowed.
- A sequence that another one [calls](called-sequences.md) is checked too, before the first step.
- A run with no part goes ahead and warns that the part isn't checked.

`testerkit validate` reports a listed part that no file has, and a profile whose fixture and sequence have no part in common.

## Default sequence

`pytest --sequence power_board` runs the file above. A plain `pytest` runs it too if `testerkit.yaml`, the project's settings file, names it:

```yaml
# testerkit.yaml
name: power_board
default_sequence: power_board
```

TesterKit never picks a sequence by itself, even if there is only one. A run without a sequence is allowed, and its results are saved like any others. It says so at the start:

```text
Running without a sequence. Available: power_board — use pytest --sequence <name>
```

pytest then runs the tests it finds, and nothing in the sequence files applies: no limits, no prompts and no cleanup from there.

## Related pages

- [Write a sequence](write-a-sequence.md): create one, run it and check the file.
- [Steps](steps.md): names, targets and settings.
- [Profiles](../profiles/profiles.md): change a sequence's settings for one situation.
- [Outcomes](../runs/outcomes.md): what passed, failed, errored, skipped and done mean.
