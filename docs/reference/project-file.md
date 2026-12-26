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
    fixture_serial_recorded: true
    instruments_in_calibration: true
    measurements_linked_to_spec: true
  characterization:
```
<!-- GENERATED:project-file-example:end -->

<!-- GENERATED:project-file:start -->
## Identity

See [Projects](../configuration/projects.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="name"></a>`name` | text | required |  |  |

## Defaults

See [Setting precedence](../configuration/setting-precedence.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="default_fixture"></a>`default_fixture` | text |  |  |  |
| <a id="default_profile"></a>`default_profile` | text |  |  |  |
| <a id="default_sequence"></a>`default_sequence` | text |  |  |  |
| <a id="default_station"></a>`default_station` | text |  |  |  |
| <a id="mock_instruments"></a>`mock_instruments` | true or false | `false` |  |  |

## Phases

See [Phases](../profiles/phases.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="phases"></a>`phases` | map of name to [phase keys](#phase-keys) | `{}` |  |  |

### Phase keys

See [Phases](../profiles/phases.md).

A phase with nothing under it takes every default.

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="all_steps_selected"></a>`all_steps_selected` | true or false | on outside `development` |  |  |
| <a id="bands_covered"></a>`bands_covered` | true or false | off |  |  |
| <a id="files_committed"></a>`files_committed` | true or false | on outside `development` |  |  |
| <a id="fixture_serial_recorded"></a>`fixture_serial_recorded` | true or false | off |  |  |
| <a id="instruments_in_calibration"></a>`instruments_in_calibration` | true or false | off |  |  |
| <a id="measurements_linked_to_spec"></a>`measurements_linked_to_spec` | true or false | off |  |  |
| <a id="required_inputs_recorded"></a>`required_inputs_recorded` | true or false | on outside `development` |  |  |
| <a id="unit_serial_recorded"></a>`unit_serial_recorded` | true or false | on outside `development` |  |  |
| <a id="verify_limit_configured"></a>`verify_limit_configured` | true or false | on outside `development` |  |  |

## Required inputs

See [Required inputs](../runs/required-inputs.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="required_inputs"></a>`required_inputs` | map of name to [prompt keys](sequence-file.md#prompt-keys) | `{}` |  |  |

## Names and units

See [Units](../limits/units.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="dimensions"></a>`dimensions` | map of name to [condition name keys](#condition-name-keys) | `{}` |  |  |
| <a id="units"></a>`units` | map of name to [unit keys](#unit-keys) | `{}` |  |  |

### Condition name keys

See [Condition names](../limits/condition-names.md).

A condition name can be written with nothing under it.

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="description"></a>`description` | text |  |  |  |

### Unit keys

See [Units](../limits/units.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="quantity"></a>`quantity` | text | required |  |  |
| <a id="si_prefix"></a>`si_prefix` | true or false | `false` |  |  |

## Storage

See [Storage settings](../data/storage-settings.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="channels"></a>`channels` | [channel keys](#channel-keys) |  |  |  |
| <a id="data_dir"></a>`data_dir` | text |  |  |  |
| <a id="files"></a>`files` | [file keys](#file-keys) |  |  |  |
| <a id="server"></a>`server` | [server keys](#server-keys) |  |  |  |
| <a id="session"></a>`session` | [session keys](#session-keys) |  |  |  |
| <a id="stream"></a>`stream` | [stream keys](#stream-keys) |  |  |  |

### Channel keys

See [Storage settings](../data/storage-settings.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="display_max_points"></a>`display_max_points` | whole number | `20000` |  |  |
| <a id="push_max_rows"></a>`push_max_rows` | whole number | `1000` |  |  |
| <a id="push_max_wait"></a>`push_max_wait` | number | `0.05` |  |  |
| <a id="push_queue_max"></a>`push_queue_max` | whole number | `10000` |  |  |
| <a id="sink_flush_interval"></a>`sink_flush_interval` | number | `0.005` |  |  |
| <a id="sink_flush_rows"></a>`sink_flush_rows` | whole number | `1000` |  |  |
| <a id="writer_flush_interval"></a>`writer_flush_interval` | number | `1.0` |  |  |
| <a id="writer_flush_threshold"></a>`writer_flush_threshold` | whole number | `100` |  |  |

### File keys

See [Storage settings](../data/storage-settings.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="backend"></a>`backend` | text |  |  |  |
| <a id="frame_push_max_rows"></a>`frame_push_max_rows` | whole number | `256` |  |  |
| <a id="frame_push_max_wait"></a>`frame_push_max_wait` | number | `0.05` |  |  |
| <a id="frame_push_queue_max"></a>`frame_push_queue_max` | whole number | `1024` |  |  |

### Session keys

See [Sessions](../data/sessions.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="abandon_grace_seconds"></a>`abandon_grace_seconds` | number | `300.0` |  |  |
| <a id="abandon_reason"></a>`abandon_reason` | text | `abandoned` |  |  |
| <a id="idle_lease_seconds"></a>`idle_lease_seconds` | number | `900.0` |  |  |

### Stream keys

See [Storage settings](../data/storage-settings.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="checkpoint_cadence"></a>`checkpoint_cadence` | number | a third of the session's idle lease |  |  |

### Server keys

See [TesterKit server](../integrations/server.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="url"></a>`url` | text |  |  |  |

## Sites

See [Sites](../fixtures/sites.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="multi_site"></a>`multi_site` | [multi-site keys](#multi-site-keys) |  |  |  |

### Multi-site keys

See [Sites](../fixtures/sites.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="child_grace_seconds"></a>`child_grace_seconds` | number | `5.0` |  |  |
<!-- GENERATED:project-file:end -->
