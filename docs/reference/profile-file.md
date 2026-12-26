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
| <a id="auto_confirm"></a>`auto_confirm` | true or false |  |  |  |
| <a id="description"></a>`description` | text |  |  |  |
| <a id="fixture"></a>`fixture` | text |  |  |  |
| <a id="mock_instruments"></a>`mock_instruments` | true or false |  |  |  |
| <a id="on_error"></a>`on_error` | text |  | `continue`, `stop` |  |
| <a id="on_fail"></a>`on_fail` | text |  | `continue`, `stop` |  |
| <a id="params"></a>`params` | map of name to any value | `{}` |  |  |
| <a id="roles"></a>`roles` | map of name to text | `{}` |  |  |
| <a id="sequence"></a>`sequence` | text |  |  |  |
| <a id="stations"></a>`stations` | list of text |  |  |  |
| <a id="steps"></a>`steps` | map of name to [step overrides](#step-overrides) | `{}` |  |  |
| <a id="test_phase"></a>`test_phase` | text |  |  |  |
| <a id="timeout_seconds"></a>`timeout_seconds` | number |  |  |  |

## Step overrides

See [Profiles](../profiles/profiles.md).

Which keys a step takes depends on its kind.

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="auto_answer"></a>`auto_answer` | any value |  |  |  |
| <a id="auto_answers"></a>`auto_answers` | map of name to any value | `{}` |  |  |
| <a id="characteristics"></a>`characteristics` | list of text | `[]` |  |  |
| <a id="connections"></a>`connections` | list of text or map of name to any value |  |  |  |
| <a id="step-overrides-description"></a>`description` | text |  |  |  |
| <a id="limits"></a>`limits` | map of name to [limit](limit-fields.md) | `{}` |  |  |
| <a id="marks"></a>`marks` | list of map of name to any value | `[]` |  |  |
| <a id="mocks"></a>`mocks` | list of [mock keys](sequence-file.md#mock-keys) | `[]` |  |  |
| <a id="step-overrides-on_error"></a>`on_error` | text |  | `continue`, `stop` |  |
| <a id="step-overrides-on_fail"></a>`on_fail` | text |  | `continue`, `stop` |  |
| <a id="step-overrides-params"></a>`params` | map of name to any value | `{}` |  |  |
| <a id="prompt"></a>`prompt` | [prompt keys](sequence-file.md#prompt-keys) |  |  |  |
| <a id="prompts"></a>`prompts` | map of name to [prompt keys](sequence-file.md#prompt-keys) | `{}` |  |  |
| <a id="requires"></a>`requires` | list of text | `[]` |  |  |
| <a id="retry"></a>`retry` | [retry keys](sequence-file.md#retry-keys) |  |  |  |
| <a id="step-overrides-roles"></a>`roles` | map of name to text | `{}` |  |  |
| <a id="skip"></a>`skip` | true or false or text |  |  |  |
| <a id="sweeps"></a>`sweeps` | list of [sweep entry](sequence-file.md#sweep-entries) | `[]` |  |  |
| <a id="step-overrides-timeout_seconds"></a>`timeout_seconds` | number |  |  |  |
<!-- GENERATED:profile-file:end -->
