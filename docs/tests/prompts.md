# Prompts

A prompt is a question or an instruction that a test run shows to the operator, the person at the bench. The run waits for the answer and saves it. This one asks for the colour of an LED:

```yaml
# sequences/led.yaml
steps:
  - name: rail_within_spec
    test: tests/test_rail.py::test_rail_within_spec
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}

  - name: led
    prompt:
      message: "What colour is the status LED?"
      prompt_type: choice
      choices: ["green", "amber", "dark"]
      limit: {nominal: "green"}
```

The file is a [sequence](../sequences/sequences.md), a list of [main](../sequences/steps.md) to run in order. It is an addition to the [`04-sequence` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/04-sequence). The first step runs a test from the example, which switches on a [mock](../stations/mocks.md) supply, leaves it on, and checks the 3.3 V supply rail. In the terminal, the prompt looks like this, with option 2 typed:

```text
[Prompt] What colour is the status LED?
  1. green
  2. amber
  3. dark
Select option: 2
```

Python's own `input()` works only at the keyboard and leaves no record. A prompt can be answered in the terminal, in the browser or by command, and its answer is saved with the results. A reading that an instrument can take needs no prompt.

## Prompt types

`prompt_type` sets what the operator can answer:

- **`confirm`** shows an instruction, such as "Seat the board". The operator presses Enter in the terminal or Confirm in the browser. There is no "no": [**Stop run**](#waiting) stops the run. This type is the default, so `prompt: "Seat the board."` is enough. For several things to do at once, such as connecting a set of leads, write one message with a line for each (`prompt: |`), so that the operator confirms once.
- **`choice`** offers the options in `choices`.
- **`text`** takes typed or scanned text, such as a label.
- **`number`** takes a number, such as a thermometer reading. `unit` sets its unit.

## Pictures

A prompt can show a picture beside its question, such as which connector to use. `image:` names a file in the project, as a path from the project's folder:

```yaml
# sequences/buck.yaml (under steps:)
  - name: connect_j3
    prompt:
      message: "Connect J3 as shown."
      image: images/connect_j3.png
```

The marker `testerkit_prompts` takes the same setting.

- The browser shows the picture with the question.
- The terminal prints the path.
- An AI agent gets the picture with the prompt and can show it in the chat.

The picture is a PNG, JPEG, GIF or WebP file. TesterKit tells them by their contents, not by the name, and doesn't make a large picture smaller. A PNG or JPEG file that is cut off is refused.

TesterKit reads the pictures before the first step, of every test that will run. A picture that is missing or can't be shown is an error then, and the run does nothing. `testerkit validate` reports it too, for a test's marker when a sequence runs the test. The run also stops before the first step when it can't save a picture in the files store. A picture that only your code names, as in `ask(PromptConfig(image=...))`, can't be checked before: the prompt is then asked without it, says that the picture can't be shown, and the run has a warning.

The run keeps the picture that the operator saw: TesterKit saves it in the [files store](../data/files.md#files-kept-once), one copy for each data folder. A later change to the file in the project, also during the run, changes nothing in what was saved. The run's page lists the pictures on its **Files** tab.

An assistant gets a picture of up to 1 MB with the prompt; for a larger one it gets the address. When the saved picture is gone or damaged, the browser and the assistant say that it can't be shown.

`image:` also works in `required_inputs:` of `testerkit.yaml`. The **Launch Test** page shows the picture under the field.

## Prompts in tests

A test can ask in the middle of its work, for example while a button is held:

```python
# tests/test_button.py
import pytest


@pytest.mark.testerkit_prompts(hold_reset="Hold the reset button down.")
def test_reset_line(prompt, measure, dmm) -> None:
    """Record the reset line while the operator holds the button."""
    prompt("hold_reset")
    measure("reset_line", dmm.measure_dc_voltage(), unit="V")
```

`testerkit_prompts` is a [marker](https://docs.pytest.org/en/stable/how-to/mark.html), a label above a test, and gives the prompt its name, `hold_reset`. `prompt` is a [fixture](tests.md#arguments) from TesterKit: it asks, waits and returns the answer. `measure`, also from TesterKit, saves a reading without judging it. `dmm` is a fixture from the example's `conftest.py`, pytest's file for shared definitions, and gives the mock multimeter. Start this test with `--no-sequence`: the example otherwise runs only the tests of its default sequence.

The marker takes the same settings as the `prompt` of a step, `limit` included. The message must have text.

## Judged answers

With a `limit`, the answer is judged. A number is compared with a [limit](../limits/limits.md) like any reading, and is saved as a [measurement](measurements.md). A choice or a text is compared with the text in `nominal`. A `confirm` takes no limit, and a limit with nothing to judge by, such as `{}`, is refused.

An answer that misses the limit is saved, and the step fails. By default, later steps still run. In a test, `prompt` fails the test at that line. For the amber LED, TesterKit's `show` command prints, among other lines:

```text
Step Results:
   0. rail_within_spec: passed (1 measurements)
   1. led: failed
      led: answer 'amber' is not as required (EQ 'green')
      observed led=amber
```

`EQ` means "equal to". `observed` marks an [output](inputs-and-outputs.md), a value saved with the step.

Without a limit, the answer is saved and a prompt step ends as [done](tests.md#test-outcome), because nothing was judged. A confirmed "Seat the board" doesn't prove that the board is seated.

## Waiting

A prompt waits without a time limit unless you set one. The time limit of a test step that asks, [`timeout_seconds`](../sequences/timeouts.md), pauses meanwhile.

To limit the wait, write `timeout_seconds` beside the prompt's `message`. When that time is over, the [run](../runs/runs.md), the results of testing one unit once, stops and ends as terminated. Steps that haven't started are left out, but the sequence's [cleanup steps](../sequences/setup-and-cleanup.md) still run. The same happens when the operator presses **Stop run** at the prompt and confirms it.

## Answer sources

A prompt can be answered from any of these places, however the run was started:

- the terminal, if the run was started in one
- the [operator screens](../operator-ui/run-page.md) in the browser, where a choice opens with nothing selected
- TesterKit's command line, from another terminal
- an [AI agent](../ai-agents/agent-runs.md) that passes on a person's answer, saved as `agent_relayed`. An answer the agent chose itself is saved as `agent`. A [phase](../profiles/phases.md) with [`require_operator_answers`](../profiles/policies.md#operator-answers) doesn't accept it. In `development`, the default, it is accepted, also on real instruments, unless you turn that policy on there.

The first valid answer counts. One that doesn't fit, such as text for a number, is refused, and the prompt stays open.

## Prompts in CI

A CI server runs tests automatically, with nobody at the bench. When the environment variable `CI` is set, a prompt without its own `timeout_seconds` stops the run at once, as terminated. Set that time, and the prompt waits as long, or turn on [auto answers](automatic-answers.md), which let the run continue in the `development` [phase](../profiles/phases.md).

## Related pages

- [Ask the operator](ask-the-operator.md): write a prompt as a step and in a test.
- [Auto answers](automatic-answers.md): run without an operator.
- [Answer a prompt](../runs/answer-a-prompt.md): answer from each place.
- [Required inputs](../runs/required-inputs.md): questions asked before the first step.
- [Sequence file](../reference/sequence-file.md): every setting of a prompt.
