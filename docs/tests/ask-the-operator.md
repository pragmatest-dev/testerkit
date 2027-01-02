# Ask the operator

At the end of this page you have a sequence that gives the operator instructions, asks questions and saves the answers. It relies on [Prompts](prompts.md), which explains the types of prompt and how an answer is judged, and on [Sequences](../sequences/sequences.md).

The files here are additions to a copy of the [`04-sequence` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/04-sequence), which has a power supply and a multimeter. Both are [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values.

## Prompt step

An instruction that comes before a test is a step of its own:

```yaml
# sequences/bench_check.yaml
steps:
  - name: seat_board
    prompt: "Seat the board and close the lid."

  - name: rail_within_spec
    test: tests/test_rail.py::test_rail_within_spec
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}
```

A prompt with only a message is a `confirm` prompt: the operator presses Enter to go on. `rail_within_spec` runs a test from the example. It switches on the supply, leaves it on, and checks the board's 3.3 V supply rail.

## Choices and limits

A question whose answer decides between pass and fail needs a `limit`. Add this step at the end:

```yaml
# sequences/bench_check.yaml (under steps:)
  - name: led
    prompt:
      message: "What colour is the status LED?"
      prompt_type: choice
      choices: ["green", "amber", "dark"]
      limit: {nominal: "green"}
      timeout_seconds: 120
```

`nominal` is the answer that passes. Any other choice, such as amber, is saved and the step fails. By default, later steps still run. Without `limit`, the answer is saved and nothing is judged.

`timeout_seconds` limits the wait to two minutes. After that, the run stops and ends as [terminated](prompts.md#waiting). Without it, the prompt waits until someone answers. To show a photo or drawing with the question, add `image:`, see [Pictures](prompts.md#pictures).

## In-test prompt

When a test has to measure while the operator does something, the test asks. Its step holds the message, and the test decides when to show it:

```yaml
# sequences/bench_check.yaml (under steps:)
  - name: reset_line
    test: tests/test_button.py::test_reset_line
    prompts:
      hold_reset: "Hold the reset button down."
```

```python
# tests/test_button.py
def test_reset_line(prompt, measure, dmm) -> None:
    """Record the reset line while the operator holds the button."""
    prompt("hold_reset")
    measure("reset_line", dmm.measure_dc_voltage(), unit="V")
```

`prompt`, `measure` and `dmm` are [fixtures](tests.md#arguments), which pytest passes to the test. The first two are from TesterKit. `dmm`, the mock multimeter, is defined in the example's `conftest.py`. `prompt("hold_reset")` shows the message, waits and returns the answer. A prompt that the test never asks for is not shown, and nothing reports it.

An entry under `prompts` takes the same settings as the `prompt` of a step, such as `prompt_type` and `limit`. To keep the message beside the test instead, use the [marker](prompts.md#prompts-in-tests) `testerkit_prompts`, a label above the test.

## Run-level answer

An answer is normally saved with its step. The room temperature describes the whole run, so save it with the run, using `level: run`:

```yaml
# sequences/bench_check.yaml (under steps:)
  - name: room_temp
    prompt:
      message: "Read the thermometer on the bench."
      prompt_type: number
      unit: "°C"
    level: run
```

`level` stands beside `prompt`, and only a prompt step takes it.

A test can save a [run-level value](inputs-and-outputs.md#run-level-values) too.

## Run and results

Start the sequence in a terminal:

```bash
pytest --sequence bench_check
```

The prompts appear between pytest's dots, here one for each step:

```text
sequences/bench_check.yaml
[Prompt] Seat the board and close the lid.
Press Enter to continue...
..
[Prompt] What colour is the status LED?
  1. green
  2. amber
  3. dark
Select option: 1
.
[Prompt] Hold the reset button down.
Press Enter to continue...
.
[Prompt] Read the thermometer on the bench.
Enter a number: 23
.                                         [100%]
```

`testerkit runs` lists the runs with their ids. `testerkit show <run id>` prints the answers saved with a step as `observed`, among other lines:

```text
Step Results:
   0. seat_board: done
      observed seat_board=True
   1. rail_within_spec: passed (1 measurements)
   2. led: passed
      observed led=green
   3. reset_line: done (1 measurements)
      observed hold_reset=True
   4. room_temp: done
```

A step is `done` when it judged nothing: its prompt has no limit, and `measure` saves a reading without judging it.

`show` doesn't print the run-level answer. `testerkit export <run id> -f json` writes it to a file, under `run_outputs`:

```json
  "run_outputs": {
    "room_temp": 23.0
  }
```

## Wrong prompt name

The name in `prompt("hold_reset")` must be the name under `prompts`. With `hold_button` in the sequence file, the step ends as errored when the test asks, and by default the later steps don't run:

```text
   3. reset_line: errored
      UsageError: prompt('hold_reset'): no such key in testerkit_prompts markers for sequences/bench_check.yaml::reset_line; known keys: ['hold_button']
```

Correct one of the two names. The message says `testerkit_prompts markers` for prompts in a sequence file too. The message ends in `known keys: none` when the test runs without the sequence that holds its prompts.

## Special cases

- **Give the serial number when you start the run.** An answer to a prompt step is saved as an answer, and the run's serial number stays empty. See [Unit identity](../runs/unit-identity.md).
- **Put quotes around `"yes"`, `"no"`, `"on"` and `"off"` in `choices`.** Without them, YAML reads true and false, and the file is refused with `YAML reads this word as false, not as text` (or `true`).

## Related pages

- [Answer a prompt](../runs/answer-a-prompt.md): answer in the browser or by command.
- [Auto answers](automatic-answers.md): run without an operator.
- [Required inputs](../runs/required-inputs.md): questions asked before the first step.
- [Setup and cleanup](../sequences/setup-and-cleanup.md): switch the supply off at the end.
- [Sequence file](../reference/sequence-file.md): every setting of a prompt.
