# Operator prompts

A prompt stops the run and asks the person at the bench to do something, or to tell you something.

Some things no instrument can do: seat the board, read a label, judge the colour of an LED. If that lives in a paper instruction, nobody can prove it was done. As a prompt, the question and the answer are saved with the run.

Don't use a prompt for anything an instrument can read. People get tired, and meters don't.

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
      unit: degC
      limit: {low: 15, high: 30}
    auto_answer: 23

  - name: led_colour
    prompt:
      message: "What colour is the status LED?"
      prompt_type: choice
      choices: ["red", "amber", "green"]
      limit: {nominal: "green"}
    auto_answer: "green"

  - name: output
    test: tests/test_board.py::test_output
    requires: [seat_board]
```

| `prompt_type` | The operator | You get |
|---|---|---|
| `confirm` | Presses Confirm, or Enter in the terminal. A plain message works this way | Nothing |
| `choice` | Picks from `choices` | The choice, as text |
| `text` | Types or scans | Text |
| `number` | Types a number | A number |

With a `limit`, the answer is judged like any reading. An amber LED fails the unit.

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

Nobody is there to answer in an automated build. Write the answer to use in their place, a **stand-in**, with `auto_answer` as above, and run with:

```bash
pytest -v --sequence bringup --auto-confirm
```

```text
sequences/bringup.yaml::seat_board PASSED
sequences/bringup.yaml::room_temp PASSED
sequences/bringup.yaml::led_colour PASSED
sequences/bringup.yaml::output PASSED
4 passed
```

A plain message is confirmed for you. Any other question in a sequence needs a stand-in, or the run stops before the first step.

Nobody looked at that LED, but the step still says passed. To keep such runs apart from real ones, TesterKit saves them as `development`, even if you asked for `production`.

## Write prompts people can act on

- **Say what to do:** "Put the board in the fixture and close the lid", not "Begin fixture procedure".
- **Ask for one thing at a time.** With two, you can't tell which one was skipped.
- **Name the exact thing:** the socket, the button, the scale to read.

## Good to know

- **A prompt waits for as long as it takes.** To give up after a while, set `timeout_seconds` inside `prompt`. On a build server, where `CI` is set, a prompt with no timeout ends the run at once.
- **Cancel, Ctrl-C and a prompt's timeout end the run** as [terminated](outcomes.md). Cleanup still runs, and a [retry](retries.md) doesn't ask again.
- **You can answer from another terminal.** `testerkit dialogs list` shows what's waiting, and `testerkit dialogs answer` answers it.
- **Put quotes around `"yes"` and `"no"` in `choices`.** Without them, YAML reads them as true and false.
