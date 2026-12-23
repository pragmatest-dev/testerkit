# Operator prompts

A prompt stops the run and asks the person at the bench to do something, or to tell you something.

Some things no instrument can do: seat the board, read a label, judge the colour of an LED. If that lives in a paper instruction, nobody can prove it was done. As a prompt, the question and the answer are saved with the run.

Don't use a prompt for anything an instrument can read. People get tired, and meters don't. For the unit's serial number, use the question TesterKit already asks [before a production run](../run-and-operate/production-runs.md#test-a-unit), not a prompt.

> **Draft note, remove before publishing.** Outputs come from an unfinished build of the phases design (`build/docs-check-phases`, `3efd4f37` plus uncommitted work, run 2026-12-23), trimmed to the lines that matter.

## Ask in a sequence

A step with `prompt` asks the operator and runs no test:

```yaml
# sequences/bringup.yaml
steps:
  - name: seat_board
    prompt: "Put the board in the fixture and close the lid."

  - name: room_temp
    prompt:
      message: "Read the thermometer on the bench."
      prompt_type: number
      unit: "°C"
      limit: {low: 15, high: 30}
    auto_answer: 23

  - name: led_colour
    prompt:
      message: "What colour is the status LED?"
      prompt_type: choice
      choices: ["red", "amber", "green"]
      limit: {nominal: "green"}
    auto_answer: "green"

  - name: rail
    test: tests/test_power_board.py::test_rail
    requires: [seat_board]
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}
```

| `prompt_type` | The operator | You get |
|---|---|---|
| `confirm` | Presses Confirm, or Enter in the terminal. A plain message works this way | Nothing |
| `choice` | Picks from `choices` | The choice, as text |
| `text` | Types or scans | Text |
| `number` | Types a number | A number |

With a `limit`, the answer is judged like any reading. An amber LED fails the unit:

```text
[Prompt] What colour is the status LED?
  1. red
  2. amber
  3. green
Select option: 2
FAILED                                                                   [ 75%]
sequences/bringup.yaml::rail PASSED                                      [100%]
AssertionError: led_colour: answer 'amber' is not as required (EQ 'green')
```

Without a `limit`, the answer is only written down, and the step is [done](../fundamentals/outcomes.md). `seat_board` proves that somebody pressed Confirm, not that the board is seated.

A wrong answer fails its own step and the run goes on, as `rail` did here. `requires: [seat_board]` protects a step that must not run unless an earlier one went well. Write it on every step that would harm the board otherwise.

### Use the answer in a later step

A test can take the answer as an argument. Here `offset` gets the temperature the operator typed:

```yaml
# sequences/bringup.yaml (one more step)
  - name: offset
    test: tests/test_offset.py::test_offset
    params: {temp: {output: room_temp}}
```

`offset` now depends on the prompt, as if you had written `requires: [room_temp]`. If the answer misses its limit, `offset` is skipped. If you run `offset` alone, the question is asked first.

Only a prompt's answer can be passed on. For a value that a test measured, measure it again or keep both readings in one test.

### Answer it

The operator can answer in the operator UI or in the terminal. The first valid answer counts.

> **The first choice is already selected in the operator UI.** An operator who presses OK without looking gives that answer. Don't put the passing answer first.

> **Ask for the board back at the end.** Put "Take the board out" under [`cleanup`](sequences.md#turn-things-on-and-off), after the step that turns the supply off. Cleanup runs in order, so if the prompt comes first, the supply stays on until someone answers. The operator is asked even when a step fails. After a cancel it's asked too, and the run waits for the answer.

## Ask inside a test

Use this when the test has to measure something straight after the answer:

```python
# tests/test_button.py
import pytest


@pytest.mark.testerkit_prompts(
    hold_button={"message": "Hold the reset button down.", "prompt_type": "confirm"},
)
def test_reset(prompt, dmm, verify):
    prompt("hold_button")
    verify("reset_line", dmm.measure_dc_voltage(), limit={"high": 0.4, "unit": "V"})
```

## Run without an operator

Nobody is there to answer in an automated build. Write the answer to use in their place with `auto_answer`, as above, and run with **auto-confirm**, which answers every prompt for the operator:

```bash
pytest -v --sequence bringup --auto-confirm
```

```text
testerkit: phase 'development'
sequences/bringup.yaml::seat_board PASSED                                [ 25%]
sequences/bringup.yaml::room_temp PASSED                                 [ 50%]
sequences/bringup.yaml::led_colour PASSED                                [ 75%]
sequences/bringup.yaml::rail PASSED                                      [100%]
4 passed
```

A plain message is confirmed for you. Any other prompt step needs an `auto_answer`, or the run stops before the first step. One that isn't among the `choices` stops it too.

For a question inside a test, put the answer on its step:

```yaml
# sequences/pick.yaml
steps:
  - name: pick
    test: tests/test_pick.py::test_pick
    auto_answers: {pick: "J2"}
```

A missing one is noticed only when the test asks, and that step is errored.

### Only in development

Nobody looked at that LED, yet the step says passed. That's why mocks and auto-confirm are only for `development`, and a rehearsal refuses them too. See [What is always refused](../fundamentals/phases.md#what-is-always-refused).

Without the flag, a production run asks the operator, and the automatic answers are not used. You can leave them in the sequence.

## Write prompts people can act on

- **Say what to do:** "Put the board in the fixture and close the lid", not "Begin fixture procedure".
- **Ask for one thing at a time.** With two, you can't tell which one was skipped.
- **Name the exact thing:** the socket, the button, the scale to read.

## Good to know

- **A prompt waits for as long as it takes.** To give up after a while, set `timeout_seconds` inside `prompt`. On a build server, where `CI` is set, a prompt with no timeout ends the run at once. Nobody can answer there, so waiting would hang the build for good.
- **Cancel, Ctrl-C and a prompt's timeout end the run** as [terminated](../fundamentals/outcomes.md). Cleanup still runs, and a [retry](retries.md) doesn't ask again.
- **You can answer from another terminal.** `testerkit dialogs list` shows what's waiting, and `testerkit dialogs answer` answers it.
- **Past answers are offered** for text, number and choice questions, newest first. The operator still has to pick or type one, and a serial number is never offered.
- **A confirm ignores text a scanner sent too early,** so a double scan can't press Confirm.
- **Put quotes around `"yes"` and `"no"` in `choices`.** Without them, YAML reads them as true and false.

OPEN: Does a test path that names every test of a sequence still run its prompt steps? If not, such a run can't start as production. (docs-plan.md, question 1)

WAITS: Y227. A choice prompt will open with nothing selected. Delete the box "The first choice is already selected" then.

WAITS: phases. Today a production run with auto-confirm on starts, and is saved as `development`.
