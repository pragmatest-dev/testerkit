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
    retry: {max_retries: 2, delay: 0.05}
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
| <a id="auto_answers"></a>`auto_answers` | map of name to any value | `{}` |  |  |
| <a id="cleanup"></a>`cleanup` | list of [step](#step-keys) | `[]` |  |  |
| <a id="description"></a>`description` | text |  |  |  |
| <a id="limits"></a>`limits` | map of name to [limit](limit-fields.md) | `{}` |  |  |
| <a id="marks"></a>`marks` | list of map of name to any value | `[]` |  |  |
| <a id="mocks"></a>`mocks` | list of [mock keys](#mock-keys) | `[]` |  |  |
| <a id="on_error"></a>`on_error` | text |  | `continue`, `stop` |  |
| <a id="on_fail"></a>`on_fail` | text |  | `continue`, `stop` |  |
| <a id="params"></a>`params` | map of name to any value | `{}` |  |  |
| <a id="prompts"></a>`prompts` | map of name to [prompt keys](#prompt-keys) | `{}` |  |  |
| <a id="reserve"></a>`reserve` | list of text | `[]` |  |  |
| <a id="retry"></a>`retry` | [retry keys](#retry-keys) |  |  |  |
| <a id="roles"></a>`roles` | list of text | `[]` |  |  |
| <a id="setup"></a>`setup` | list of [step](#step-keys) | `[]` |  |  |
| <a id="steps"></a>`steps` | list of [step](#step-keys) | `[]` |  |  |
| <a id="sweeps"></a>`sweeps` | list of [sweep entry](#sweep-entries) | `[]` |  |  |
| <a id="timeout_seconds"></a>`timeout_seconds` | number |  |  |  |

## Step kinds

See [Steps](../sequences/steps.md).

| Kind | Meaning |
|---|---|
| <a id="action"></a>`action` | A step of code that does something and is not meant to judge. |
| <a id="prompt"></a>`prompt` | A step that asks the operator: one dialog, optionally judged. |
| <a id="sequence"></a>`sequence` | A step that runs another sequence; it sets only what the callee declares. |
| <a id="test"></a>`test` | One test step of a sequence. |

## Step keys

See [Steps](../sequences/steps.md).

| Key | Type | Default | Allowed | Step kinds | Meaning |
|---|---|---|---|---|---|
| <a id="auto_answer"></a>`auto_answer` | any value |  |  | `prompt` |  |
| <a id="step-keys-auto_answers"></a>`auto_answers` | map of name to any value | `{}` |  | `test`, `action` |  |
| <a id="characteristics"></a>`characteristics` | list of text | `[]` |  | `test`, `action` |  |
| <a id="connections"></a>`connections` | list of text or map of name to any value |  |  | `test`, `action` |  |
| <a id="step-keys-description"></a>`description` | text |  |  | all |  |
| <a id="level"></a>`level` | text |  | `run` | `prompt` |  |
| <a id="step-keys-limits"></a>`limits` | map of name to [limit](limit-fields.md) | `{}` |  | `test` |  |
| <a id="step-keys-marks"></a>`marks` | list of map of name to any value | `[]` |  | `test`, `action` |  |
| <a id="step-keys-mocks"></a>`mocks` | list of [mock keys](#mock-keys) | `[]` |  | `test`, `action` |  |
| <a id="name"></a>`name` | text | required |  | all |  |
| <a id="step-keys-on_error"></a>`on_error` | text |  | `continue`, `stop` | all |  |
| <a id="step-keys-on_fail"></a>`on_fail` | text |  | `continue`, `stop` | all |  |
| <a id="step-keys-params"></a>`params` | map of name to any value | `{}` |  | all |  |
| <a id="step-keys-prompt"></a>`prompt` | [prompt keys](#prompt-keys) | required |  | `prompt` |  |
| <a id="step-keys-prompts"></a>`prompts` | map of name to [prompt keys](#prompt-keys) | `{}` |  | `test`, `action` |  |
| <a id="requires"></a>`requires` | list of text | `[]` |  | all |  |
| <a id="step-keys-retry"></a>`retry` | [retry keys](#retry-keys) |  |  | `test`, `action` |  |
| <a id="step-keys-roles"></a>`roles` | map of name to text | `{}` |  | `test`, `action`, `sequence` |  |
| <a id="skip"></a>`skip` | true or false or text |  |  | all |  |
| <a id="step-keys-sweeps"></a>`sweeps` | list of [sweep entry](#sweep-entries) | `[]` |  | all |  |
| <a id="step-keys-timeout_seconds"></a>`timeout_seconds` | number |  |  | `test`, `action` |  |

## Prompt keys

See [Prompts](../tests/prompts.md).

A prompt can also be written as one line of text, which is its `message`.

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="choices"></a>`choices` | list of text |  |  |  |
| <a id="limit"></a>`limit` | [limit](limit-fields.md) |  |  |  |
| <a id="message"></a>`message` | text | required |  |  |
| <a id="prompt_type"></a>`prompt_type` | text | `confirm` | `confirm`, `choice`, `text`, `number` |  |
| <a id="prompt-keys-timeout_seconds"></a>`timeout_seconds` | whole number |  |  |  |
| <a id="unit"></a>`unit` | [unit symbol](units.md) |  |  |  |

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
| <a id="target"></a>`target` | text | required |  |  |

## Retry keys

See [Retries](../tests/retries.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="delay"></a>`delay` | number | `0.0` |  |  |
| <a id="max_retries"></a>`max_retries` | whole number | `0` |  |  |
| <a id="when"></a>`when` | text |  | `failed`, `errored` |  |
<!-- GENERATED:sequence-file:end -->
