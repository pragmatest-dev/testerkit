# Sequence file

Every key of a sequence file, `sequences/<id>.yaml`.

<!-- GENERATED:sequence-file-example:start -->
```yaml
# examples/04-sequence/sequences/rail.yaml
limits:
  v_rail: {low: 3.2, high: 3.4, unit: V}
steps:
  - name: rail_within_spec
    test: tests/test_rail.py::test_rail_within_spec
  - name: rail_holds_across_input
    test: tests/test_rail.py::test_rail_holds_across_input
    sweeps:
      - {vin: [3.3, 5.0, 5.5]}
  - name: intermittent_glitch
    test: tests/test_rail.py::test_intermittent_glitch
    retry: {max_retries: 2, delay_seconds: 0.05}
  - name: idle_current
    test: tests/test_rail.py::TestIdle::test_idle_current
    limits:
      i_idle: {low: 0.0, high: 0.1, unit: A}
  - name: no_load_voltage
    test: tests/test_rail.py::TestIdle::test_no_load_voltage
```
<!-- GENERATED:sequence-file-example:end -->

<!-- GENERATED:sequence-file:start -->
## Sequence keys

See [Sequences](../sequences/sequences.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="auto_answers"></a>`auto_answers` | map of name to any value | `{}` |  | Answers that TesterKit gives by itself for all steps, by the name of the prompt. |
| <a id="cleanup"></a>`cleanup` | list of [step](#step-keys) | `[]` |  | Steps that run last, whatever happened before, such as switching off the supply. |
| <a id="description"></a>`description` | text |  |  | What the sequence tests, as free text; not saved with results. |
| <a id="limits"></a>`limits` | map of name to [limit](limit-fields.md) | `{}` |  | Limits for all steps, by the name of the measurement. |
| <a id="main"></a>`main` | list of [step](#step-keys) | `[]` |  | Steps that test the unit, in order; `main` and `steps` are the same list, and a file uses one of them. |
| <a id="marks"></a>`marks` | list of map of name to any value | `[]` |  | `pytest` marks of plugins for all steps, such as `flaky`, each with its value. |
| <a id="mocks"></a>`mocks` | list of [mock keys](#mock-keys) | `[]` |  | What is mocked in all steps, and what the mock returns. |
| <a id="on_error"></a>`on_error` | text |  | `continue`, `stop` | What happens after an error in a step: `continue` or `stop`; left out, `stop`. |
| <a id="on_fail"></a>`on_fail` | text |  | `continue`, `stop` | What happens after a step failed: `continue` or `stop`; left out, `continue`. |
| <a id="params"></a>`params` | map of name to any value | `{}` |  | Params of the sequence with their values, which steps, a profile or a call can use. |
| <a id="parts"></a>`parts` | list of text |  |  | Parts that the sequence is for, by file name; left out, any part. |
| <a id="prompts"></a>`prompts` | map of name to [prompt keys](#prompt-keys) | `{}` |  | Questions that the tests ask the operator, by name, for all steps. |
| <a id="reserve"></a>`reserve` | list of text | `[]` |  | Roles of the instruments that the sequence keeps from before its first step until after its last. |
| <a id="retry"></a>`retry` | [retry keys](#retry-keys) |  |  | How often and when each step is tried again, where a step doesn't say otherwise. |
| <a id="roles"></a>`roles` | list of text | `[]` |  | Instrument roles that a call of this sequence can assign. |
| <a id="setup"></a>`setup` | list of [step](#step-keys) | `[]` |  | Steps that run first, such as switching on the supply. |
| <a id="sweeps"></a>`sweeps` | list of [sweep entry](#sweep-entries) | `[]` |  | Values that the whole sequence is repeated with; every combination is one vector. |
| <a id="timeout_seconds"></a>`timeout_seconds` | number |  |  | Seconds that the whole sequence may take, from its first setup step to the end of its last step; cleanup steps are never cut off by it. |

## Step kinds

See [Steps](../sequences/steps.md).

| Kind | Meaning |
|---|---|
| <a id="action"></a>`action` | A step of code that does something and is not meant to judge. |
| <a id="prompt"></a>`prompt` | A step that asks the operator: one prompt, optionally judged. |
| <a id="sequence"></a>`sequence` | A step that runs another sequence; it sets only what the callee declares. |
| <a id="test"></a>`test` | One test step of a sequence. |

## Step keys

See [Steps](../sequences/steps.md).

| Key | Type | Default | Allowed | Step kinds | Meaning |
|---|---|---|---|---|---|
| <a id="auto_answer"></a>`auto_answer` | any value |  |  | `prompt` | Answer that TesterKit gives by itself when a run uses auto answers. |
| <a id="step-keys-auto_answers"></a>`auto_answers` | map of name to any value | `{}` |  | `test`, `action` | Answers that TesterKit gives by itself, by the name of the prompt, when a run uses auto answers. |
| <a id="characteristics"></a>`characteristics` | list of text | `[]` |  | `test`, `action` | Characteristics of the part that the step tests, by name; the step uses the connections at their pins. |
| <a id="connections"></a>`connections` | list of text or map of name to any value |  |  | `test`, `action` | Connections that the step uses: a list of names from the fixture, or the channels of each instrument role. |
| <a id="step-keys-description"></a>`description` | text |  |  | all | What the step does, as free text. |
| <a id="level"></a>`level` | text |  | `run` | `prompt` | `run` saves the answer with the run, not only with the step. |
| <a id="step-keys-limits"></a>`limits` | map of name to [limit](limit-fields.md) | `{}` |  | `test` | Limits of the step's measurements, by the name of the measurement; `null` records the value without judging it. |
| <a id="step-keys-marks"></a>`marks` | list of map of name to any value | `[]` |  | `test`, `action` | `pytest` marks of plugins, such as `flaky`, each with its value. |
| <a id="step-keys-mocks"></a>`mocks` | list of [mock keys](#mock-keys) | `[]` |  | `test`, `action` | What is mocked in this step, and what the mock returns. |
| <a id="name"></a>`name` | text | required |  | all | Name of the step in results and in `requires`. |
| <a id="step-keys-on_error"></a>`on_error` | text |  | `continue`, `stop` | all | What happens after an error in the step: `continue` or `stop`; left out, the setting of the sequence, and without one `stop`. |
| <a id="step-keys-on_fail"></a>`on_fail` | text |  | `continue`, `stop` | all | What happens after the step failed: `continue` or `stop`; left out, the setting of the sequence, and without one `continue`. |
| <a id="step-keys-params"></a>`params` | map of name to any value | `{}` |  | all | Values that the test receives as arguments, by name. |
| <a id="step-keys-prompt"></a>`prompt` | [prompt keys](#prompt-keys) | required |  | `prompt` | Question that the step asks the operator. |
| <a id="step-keys-prompts"></a>`prompts` | map of name to [prompt keys](#prompt-keys) | `{}` |  | `test`, `action` | Questions that the test asks the operator, by name; `null` removes an inherited one. |
| <a id="requires"></a>`requires` | list of text | `[]` |  | all | Names of the steps that must have ended as passed or done before this one runs; otherwise it is skipped. |
| <a id="step-keys-retry"></a>`retry` | [retry keys](#retry-keys) |  |  | `test`, `action` | How often and when the step is tried again. |
| <a id="step-keys-roles"></a>`roles` | map of name to text | `{}` |  | `test`, `action`, `sequence` | Which instrument of the station the step uses for a role that the test names. |
| <a id="skip"></a>`skip` | true or false or text |  |  | all | `true` or a reason skips the step. |
| <a id="step-keys-sweeps"></a>`sweeps` | list of [sweep entry](#sweep-entries) | `[]` |  | all | Values that the step is repeated with; every combination is one vector. |
| <a id="step-keys-timeout_seconds"></a>`timeout_seconds` | number |  |  | `test`, `action`, `sequence` | Seconds that the step may take before it is stopped, or one run of the sequence that the step calls; waiting for an operator doesn't count. |

## Prompt keys

See [Prompts](../tests/prompts.md).

A prompt can also be written as one line of text, which is its `message`.

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="choices"></a>`choices` | list of text |  |  | Answers to choose from, for the type `choice`. |
| <a id="image"></a>`image` | text |  |  | Picture shown with the question: a file in the project, as a path from the project's folder, such as `images/connect_j3.png`. |
| <a id="limit"></a>`limit` | [limit](limit-fields.md) |  |  | What the answer must be to pass: `low` and `high` for a number, `nominal` for a text or a choice. |
| <a id="message"></a>`message` | text | required |  | Text that the operator reads. |
| <a id="prompt_type"></a>`prompt_type` | text | `confirm` | `confirm`, `choice`, `text`, `number` | How the operator answers: with a button, a choice from a list, a text or a number. |
| <a id="prompt-keys-timeout_seconds"></a>`timeout_seconds` | number |  |  | Seconds to wait for the answer before the run stops; left out, the run waits without a limit. |
| <a id="unit"></a>`unit` | [unit symbol](units.md) |  |  | Unit of the number that the operator enters. |

## Sweep entries

See [Sweeps](../tests/sweeps.md).

A sweep entry maps each swept name to its values; the arguments listed for a generator are every argument it knows.

| Values | Written as |
|---|---|
| list | `[1, 2, 3]` |
| from a param | `{param: name}` |
| <a id="linear"></a>`linear` | `{linear: {start, stop, step, count}}` |
| <a id="logarithmic"></a>`logarithmic` | `{logarithmic: {start, stop, count}}` |
| <a id="repeat"></a>`repeat` | `{repeat: {value, count}}` |

## Mock keys

See [Mocks](../stations/mocks.md).

Every key besides `target` is passed to `unittest.mock.patch.object`.

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="target"></a>`target` | text | required |  | What is replaced: a fixture and its attribute, such as `dmm.measure_voltage`. |

## Retry keys

See [Retries](../tests/retries.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="delay_seconds"></a>`delay_seconds` | number | `0.0` |  | Seconds between two attempts. |
| <a id="max_retries"></a>`max_retries` | whole number | `0` |  | How many more times the test runs after its first attempt. |
| <a id="when"></a>`when` | text |  | `failed`, `errored` | Which result is tried again: `failed` or `errored`; left out, both. |
<!-- GENERATED:sequence-file:end -->
