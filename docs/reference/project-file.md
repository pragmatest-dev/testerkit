# Project file

Every key of `testerkit.yaml`.

<!-- GENERATED:project-file-example:start -->
```yaml
# examples/07-profiles/testerkit.yaml
name: profiles-example
data_dir: data   # keep example data local — don't pollute global
default_station: bench_01
default_fixture: buck_3v3_bench
default_sequence: rail
mock_instruments: true
default_profile: development
phases:
  production:
    require_fixture_serial_number: true
    require_calibration: true
    require_characteristics: true
  characterization:
```
<!-- GENERATED:project-file-example:end -->

<!-- GENERATED:project-file:start -->
## Identity

See [Projects](../configuration/projects.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="name"></a>`name` | text | required |  | Name of the project, saved with each run. |

## Defaults

See [Setting precedence](../configuration/setting-precedence.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="default_fixture"></a>`default_fixture` | text |  |  | Fixture that a run uses when neither an option nor the profile names one. |
| <a id="default_profile"></a>`default_profile` | text |  |  | Profile that a run uses when no option names one. |
| <a id="default_sequence"></a>`default_sequence` | text |  |  | Sequence that a run uses when neither an option nor the profile names one. |
| <a id="default_station"></a>`default_station` | text |  |  | Station that a run uses when neither an option nor the name of the computer picks one. |
| <a id="mock_instruments"></a>`mock_instruments` | true or false | `false` |  | `true` runs with mocks in place of the instruments, when neither an option nor the profile says otherwise. |

## Phases

See [Phases](../profiles/phases.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="phases"></a>`phases` | map of name to [phase keys](#phase-keys) | `{}` |  | Phases besides `development`, by name, each with what it asks of a run. |

### Phase keys

See [Phases](../profiles/phases.md).

A phase with nothing under it takes every default.

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="require_all_steps"></a>`require_all_steps` | true or false | on outside `development` |  | The run must contain all steps of its sequence. |
| <a id="require_band_coverage"></a>`require_band_coverage` | true or false | off |  | The instruments must state their accuracy for all conditions of the part. |
| <a id="require_calibration"></a>`require_calibration` | true or false | off |  | The calibration of each real instrument must not have expired, or the run doesn't start. |
| <a id="require_characteristics"></a>`require_characteristics` | true or false | off |  | Each reading must name a characteristic of the part, or the step fails. |
| <a id="require_committed_files"></a>`require_committed_files` | true or false | on outside `development` |  | The files that the run uses must be committed to git. |
| <a id="require_fixture_serial_number"></a>`require_fixture_serial_number` | true or false | off |  | The run must have the serial number of the fixture, when the fixture is `serialized`. |
| <a id="require_inputs"></a>`require_inputs` | true or false | on outside `development` |  | Each of the `required_inputs` must have a value. |
| <a id="require_limits"></a>`require_limits` | true or false | on outside `development` |  | Each `verify` must have a limit; without one the step ends with an error. |
| <a id="require_operator_answers"></a>`require_operator_answers` | true or false | on outside `development` |  | A person must answer the run's prompts: auto answers are refused. |
| <a id="require_real_hardware"></a>`require_real_hardware` | true or false | on outside `development` |  | The run must use real instruments: no mock instruments and no `mocks:`. |
| <a id="require_uut_serial_number"></a>`require_uut_serial_number` | true or false | on outside `development` |  | The run must have the serial number of the unit. |

## Required inputs

See [Required inputs](../runs/required-inputs.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="required_inputs"></a>`required_inputs` | map of name to [prompt keys](sequence-file.md#prompt-keys) | `{}` |  | Questions that are asked when a run starts, by name, such as an order number, with every key of a prompt except `limit`; the answers are saved with the run. |

## Names and units

See [Units](../limits/units.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="condition_names"></a>`condition_names` | map of name to [condition name keys](#condition-name-keys) | `{}` |  | Names of the conditions that the project uses; TesterKit warns about a `when:` name that is close to a listed one but not the same. |
| <a id="units"></a>`units` | map of name to [unit keys](#unit-keys) | `{}` |  | Units of your own, by symbol, besides the ones that TesterKit knows. |

### Condition name keys

See [Condition names](../limits/condition-names.md).

A condition name can be written with nothing under it.

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="description"></a>`description` | text |  |  | What the condition is, as free text. |

### Unit keys

See [Units](../limits/units.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="quantity"></a>`quantity` | text | required |  | What the unit measures: a quantity from the units list, such as `voltage`. |
| <a id="si_prefix"></a>`si_prefix` | true or false | `false` |  | Only for TesterKit's own units: `true` is refused for a unit of yours. |

## Storage

See [Storage settings](../data/storage-settings.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="channels"></a>`channels` | [channel keys](#channel-keys) |  |  | Settings for recording channels. |
| <a id="data_dir"></a>`data_dir` | text |  |  | Folder where runs and recordings are saved; left out, a folder for your user account. |
| <a id="files"></a>`files` | [file keys](#file-keys) |  |  | Settings for saved files such as pictures and waveforms. |
| <a id="server"></a>`server` | [server keys](#server-keys) |  |  | Server that receives the results. |
| <a id="session"></a>`session` | [session keys](#session-keys) |  |  | Settings for closing sessions that were lost. |
| <a id="stream"></a>`stream` | [stream keys](#stream-keys) |  |  | Settings for long recordings. |

### Channel keys

See [Storage settings](../data/storage-settings.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="display_max_points"></a>`display_max_points` | whole number | `20000` |  | Most samples that a chart draws as they are; a longer recording is reduced for the chart, never in the saved data. |
| <a id="push_max_rows"></a>`push_max_rows` | whole number | `1000` |  | How many samples are collected before they are sent to the live charts. |
| <a id="push_max_wait_seconds"></a>`push_max_wait_seconds` | number | `0.05` |  | Longest time in seconds that samples wait before they are sent to the live charts; a shorter time makes the charts react faster but costs speed when several programs record at once. |
| <a id="push_queue_max"></a>`push_queue_max` | whole number | `10000` |  | How many samples may wait to be sent to the live charts; when more wait, the oldest are left out of the live chart but stay in the saved data. |
| <a id="sink_flush_interval_seconds"></a>`sink_flush_interval_seconds` | number | `0.005` |  | Longest time in seconds that `testerkit.channels.stream` holds samples before it passes them on. |
| <a id="sink_flush_rows"></a>`sink_flush_rows` | whole number | `1000` |  | How many samples `testerkit.channels.stream` collects before it passes them on. |
| <a id="writer_flush_interval_seconds"></a>`writer_flush_interval_seconds` | number | `1.0` |  | Longest time in seconds that samples wait before they are written to disk. |
| <a id="writer_flush_threshold"></a>`writer_flush_threshold` | whole number | `100` |  | How many samples are collected before they are written to disk. |

### File keys

See [Storage settings](../data/storage-settings.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="backend"></a>`backend` | text |  |  | Where saved files such as pictures and waveforms are kept: a folder or an address such as `s3://bucket/folder`; left out, they are in the data folder. |
| <a id="frame_push_max_rows"></a>`frame_push_max_rows` | whole number | `256` |  | Accepted, but has no effect in this version. |
| <a id="frame_push_max_wait"></a>`frame_push_max_wait` | number | `0.05` |  | Accepted, but has no effect in this version. |
| <a id="frame_push_queue_max"></a>`frame_push_queue_max` | whole number | `1024` |  | Accepted, but has no effect in this version. |

### Session keys

See [Sessions](../data/sessions.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="abandon_grace_seconds"></a>`abandon_grace_seconds` | number | `300.0` |  | Further seconds that TesterKit waits before it closes a lost session. |
| <a id="abandon_reason"></a>`abandon_reason` | text | `abandoned` |  | Reason that is saved with a session that TesterKit closed because it was lost. |
| <a id="idle_lease_seconds"></a>`idle_lease_seconds` | number | `900.0` |  | Seconds without a sign of life after which a session on another computer counts as lost, at least 900. |

### Stream keys

See [Storage settings](../data/storage-settings.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="checkpoint_interval_seconds"></a>`checkpoint_interval_seconds` | number | a third of the session's idle lease |  | Seconds between the signs of life of a long recording, less than `idle_lease_seconds`; left out, a third of it. |

### Server keys

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="url"></a>`url` | text |  |  | Address of the server that `testerkit connect` and `testerkit forward` use when no option or environment variable names one. |

## Sites

See [Sites](../fixtures/sites.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="multi_site"></a>`multi_site` | [multi-site keys](#multi-site-keys) |  |  | Settings for testing several units at the same time. |

### Multi-site keys

See [Sites](../fixtures/sites.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="child_grace_seconds"></a>`child_grace_seconds` | number | `5.0` |  | Seconds that each site has to disconnect its instruments after Ctrl-\, before it is ended by force. |
<!-- GENERATED:project-file:end -->
