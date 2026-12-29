# Profile file

Every key of a profile file, `profiles/<name>.yaml`.

Under `steps:`, an entry of `limits`, `params`, `prompts`, `auto_answers` or `roles` replaces the step's entry of the same name, and the others stay. `name: null` under `limits`, `params`, `prompts` or `roles` removes one. Every other key replaces the step's setting whole. See [Setting precedence](../configuration/setting-precedence.md#named-entries).

<!-- GENERATED:profile-file-example:start -->
```yaml
# examples/07-profiles/profiles/production.yaml
sequence: rail
test_phase: production
stations: [bench_01]
fixture: buck_3v3_bench
steps:
  within_spec:
    limits:
      v_rail: {characteristic: rail_3v3, tolerance_pct: 1}
  holds_across_input:
    limits:
      v_rail: {characteristic: rail_3v3, tolerance_pct: 1}
```
<!-- GENERATED:profile-file-example:end -->

<!-- GENERATED:profile-file:start -->
## Profile keys

See [Profiles](../profiles/profiles.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="description"></a>`description` | text |  |  | What the profile is for, as free text. |
| <a id="fixture"></a>`fixture` | text |  |  | Fixture that the run uses when no option names one: its file name in `fixtures/` without `.yaml`. |
| <a id="mock_instruments"></a>`mock_instruments` | true or false |  |  | `true` runs with mocks in place of the instruments, `false` with real ones; left out, the setting of the project. |
| <a id="on_error"></a>`on_error` | text |  | `continue`, `stop` | What happens after an error in a step: `continue` or `stop`, where a step doesn't say otherwise; needs a sequence. |
| <a id="on_fail"></a>`on_fail` | text |  | `continue`, `stop` | What happens after a step failed: `continue` or `stop`, where a step doesn't say otherwise; needs a sequence. |
| <a id="params"></a>`params` | map of name to any value | `{}` |  | Values for the params of the sequence, by name; needs `sequence`. |
| <a id="roles"></a>`roles` | map of name to text | `{}` |  | Which instrument of the station the sequence uses for each of its roles; needs `sequence`. |
| <a id="sequence"></a>`sequence` | text |  |  | Sequence that the profile runs: its file name in `sequences/` without `.yaml`. |
| <a id="stations"></a>`stations` | list of text |  |  | Stations that the profile may run on, by file name; a run on another one doesn't start. |
| <a id="steps"></a>`steps` | map of name to [step overrides](#step-overrides) | `{}` |  | Settings that the profile changes, by the name of the step. |
| <a id="test_phase"></a>`test_phase` | text |  |  | Phase that the run belongs to when no option names one, such as `production`. |
| <a id="timeout_seconds"></a>`timeout_seconds` | number |  |  | Seconds that the whole sequence of the run may take, in place of the value at the top of the sequence; needs a sequence. |
| <a id="use_auto_answers"></a>`use_auto_answers` | true or false |  |  | `true` gives the auto answers, so nothing is asked. |

## Step overrides

See [Profiles](../profiles/profiles.md).

Which keys a step takes depends on its kind.

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="auto_answer"></a>`auto_answer` | any value |  |  | Answer of a prompt step that TesterKit gives by itself when a run answers prompts automatically. |
| <a id="auto_answers"></a>`auto_answers` | map of name to any value | `{}` |  | Answers that TesterKit gives by itself, by the name of the prompt, when a run uses auto answers. |
| <a id="characteristics"></a>`characteristics` | list of text | `[]` |  | Characteristics of the part that the step tests, by name; the step uses the connections at their pins. |
| <a id="connections"></a>`connections` | list of text or map of name to any value |  |  | Connections that the step uses: a list of names from the fixture, or the channels of each instrument role. |
| <a id="step-overrides-description"></a>`description` | text |  |  | What the step does, as free text. |
| <a id="limits"></a>`limits` | map of name to [limit](limit-fields.md) | `{}` |  | Limits of the step's measurements, by name, in place of those of the sequence; `null` records the value without judging it. |
| <a id="marks"></a>`marks` | list of map of name to any value | `[]` |  | `pytest` marks of plugins, such as `flaky`, each with its value. |
| <a id="mocks"></a>`mocks` | list of [mock keys](sequence-file.md#mock-keys) | `[]` |  | What is mocked in this step, and what the mock returns. |
| <a id="step-overrides-on_error"></a>`on_error` | text |  | `continue`, `stop` | What happens after an error in the step: `continue` or `stop`. |
| <a id="step-overrides-on_fail"></a>`on_fail` | text |  | `continue`, `stop` | What happens after the step failed: `continue` or `stop`. |
| <a id="step-overrides-params"></a>`params` | map of name to any value | `{}` |  | Values that the test receives as arguments, by name. |
| <a id="prompt"></a>`prompt` | [prompt keys](sequence-file.md#prompt-keys) |  |  | Question of a prompt step, in place of the whole one in the sequence. |
| <a id="prompts"></a>`prompts` | map of name to [prompt keys](sequence-file.md#prompt-keys) | `{}` |  | Questions that the test asks the operator, by name, in place of those of the sequence; `null` removes one. |
| <a id="requires"></a>`requires` | list of text | `[]` |  | Names of the steps that must have ended as passed or done before this one runs; otherwise it is skipped. |
| <a id="retry"></a>`retry` | [retry keys](sequence-file.md#retry-keys) |  |  | How often and when the step is tried again. |
| <a id="step-overrides-roles"></a>`roles` | map of name to text | `{}` |  | Which instrument of the station the step uses for a role that the test names; `null` removes the one that the sequence sets. |
| <a id="skip"></a>`skip` | true or false or text |  |  | `true` or a reason skips the step; `false` runs a step that the sequence skips. |
| <a id="sweeps"></a>`sweeps` | list of [sweep entry](sequence-file.md#sweep-entries) | `[]` |  | Values that the step is repeated with; every combination is one vector. |
| <a id="step-overrides-timeout_seconds"></a>`timeout_seconds` | number |  |  | Seconds that the step may take before it is stopped, or one run of the sequence that the step calls; waiting for an operator doesn't count. |
<!-- GENERATED:profile-file:end -->
