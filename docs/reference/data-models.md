# Data models

The fields of the objects the API returns.

<!-- GENERATED:data-models:start -->
## Run

See [Runs](../runs/runs.md).

### `RunRow`

One row from the `runs` table — denormalized run-level summary.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="config_hash"></a>`config_hash` | str or None |  |  |
| <a id="ended_at"></a>`ended_at` | datetime or None |  |  |
| <a id="env_fingerprint"></a>`env_fingerprint` | str or None |  |  |
| <a id="file_path"></a>`file_path` | str or None |  |  |
| <a id="fixture_definition"></a>`fixture_definition` | str or None |  |  |
| <a id="fixture_manufacturer"></a>`fixture_manufacturer` | str or None |  |  |
| <a id="fixture_model"></a>`fixture_model` | str or None |  |  |
| <a id="fixture_serial_number"></a>`fixture_serial_number` | str or None |  |  |
| <a id="git_branch"></a>`git_branch` | str or None |  |  |
| <a id="git_commit"></a>`git_commit` | str or None |  |  |
| <a id="git_remote"></a>`git_remote` | str or None |  |  |
| <a id="machine_id"></a>`machine_id` | str or None |  |  |
| <a id="message"></a>`message` | str or None |  |  |
| <a id="num_measurements"></a>`num_measurements` | int or None |  |  |
| <a id="num_steps"></a>`num_steps` | int or None |  |  |
| <a id="operator_id"></a>`operator_id` | str or None |  |  |
| <a id="operator_name"></a>`operator_name` | str or None |  |  |
| <a id="outcome"></a>`outcome` | str or None |  |  |
| <a id="part_definition"></a>`part_definition` | str or None |  |  |
| <a id="part_name"></a>`part_name` | str or None |  |  |
| <a id="part_revision"></a>`part_revision` | str or None |  |  |
| <a id="profile_id"></a>`profile_id` | str or None |  |  |
| <a id="project_name"></a>`project_name` | str or None |  |  |
| <a id="python_version"></a>`python_version` | str or None |  |  |
| <a id="run_id"></a>`run_id` | str or None |  |  |
| <a id="sequence_id"></a>`sequence_id` | str or None |  |  |
| <a id="session_id"></a>`session_id` | str or None |  |  |
| <a id="site_index"></a>`site_index` | int or None |  |  |
| <a id="site_name"></a>`site_name` | str or None |  |  |
| <a id="started_at"></a>`started_at` | datetime or None |  |  |
| <a id="station_definition"></a>`station_definition` | str or None |  |  |
| <a id="station_hostname"></a>`station_hostname` | str or None |  |  |
| <a id="station_location"></a>`station_location` | str or None |  |  |
| <a id="station_manufacturer"></a>`station_manufacturer` | str or None |  |  |
| <a id="station_model"></a>`station_model` | str or None |  |  |
| <a id="station_name"></a>`station_name` | str or None |  |  |
| <a id="station_serial_number"></a>`station_serial_number` | str or None |  |  |
| <a id="station_timezone"></a>`station_timezone` | str or None |  |  |
| <a id="station_utc_offset_minutes"></a>`station_utc_offset_minutes` | int or None |  |  |
| <a id="test_phase"></a>`test_phase` | str or None |  |  |
| <a id="testerkit_version"></a>`testerkit_version` | str or None |  |  |
| <a id="uut_identity_source"></a>`uut_identity_source` | str or None |  |  |
| <a id="uut_lot_number"></a>`uut_lot_number` | str or None |  |  |
| <a id="uut_part_number"></a>`uut_part_number` | str or None |  |  |
| <a id="uut_revision"></a>`uut_revision` | str or None |  |  |
| <a id="uut_serial_number"></a>`uut_serial_number` | str or None |  |  |

### `RunView`

A complete test run with nested steps, instruments, and measurements.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="runview-ended_at"></a>`ended_at` | datetime or None |  |  |
| <a id="runview-fixture_definition"></a>`fixture_definition` | str or None |  |  |
| <a id="runview-message"></a>`message` | str or None |  |  |
| <a id="runview-outcome"></a>`outcome` | str or None |  |  |
| <a id="runview-part_definition"></a>`part_definition` | str or None |  |  |
| <a id="runview-profile_id"></a>`profile_id` | str or None |  |  |
| <a id="runview-run_id"></a>`run_id` | str | required |  |
| <a id="runview-sequence_id"></a>`sequence_id` | str or None |  |  |
| <a id="runview-session_id"></a>`session_id` | str or None |  |  |
| <a id="runview-started_at"></a>`started_at` | datetime or None |  |  |
| <a id="runview-station_definition"></a>`station_definition` | str or None |  |  |
| <a id="steps"></a>`steps` | list[[StepView](#stepview)] | `[]` |  |
| <a id="runview-test_phase"></a>`test_phase` | str or None |  |  |
| <a id="runview-uut_part_number"></a>`uut_part_number` | str or None |  |  |
| <a id="runview-uut_serial_number"></a>`uut_serial_number` | str or None |  |  |

### `StepView`

A test step with its instruments and measurements.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="duration_s"></a>`duration_s` | float or None |  |  |
| <a id="stepview-ended_at"></a>`ended_at` | datetime or None |  |  |
| <a id="instruments"></a>`instruments` | list[[InstrumentView](#instrumentview)] | `[]` |  |
| <a id="measurements"></a>`measurements` | list[[MeasurementView](#measurementview)] | `[]` |  |
| <a id="stepview-message"></a>`message` | str or None |  |  |
| <a id="stepview-outcome"></a>`outcome` | str or None |  |  |
| <a id="stepview-started_at"></a>`started_at` | datetime or None |  |  |
| <a id="step_index"></a>`step_index` | int | required |  |
| <a id="step_name"></a>`step_name` | str | required |  |
| <a id="step_path"></a>`step_path` | str |  |  |
| <a id="step_retry"></a>`step_retry` | int | `0` |  |
| <a id="step_section"></a>`step_section` | str or None |  |  |
| <a id="vector_outer_index"></a>`vector_outer_index` | int or None |  |  |

### `InstrumentView`

An instrument as connected during a test step.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="cal_certificate"></a>`cal_certificate` | str or None |  |  |
| <a id="cal_due"></a>`cal_due` | str or None |  |  |
| <a id="cal_lab"></a>`cal_lab` | str or None |  |  |
| <a id="cal_last"></a>`cal_last` | str or None |  |  |
| <a id="cal_source"></a>`cal_source` | str or None |  |  |
| <a id="connected"></a>`connected` | bool | `false` |  |
| <a id="definition"></a>`definition` | str or None |  |  |
| <a id="driver"></a>`driver` | str or None |  |  |
| <a id="firmware"></a>`firmware` | str or None |  |  |
| <a id="identity_source"></a>`identity_source` | str or None |  |  |
| <a id="manufacturer"></a>`manufacturer` | str or None |  |  |
| <a id="mocked"></a>`mocked` | bool | `false` |  |
| <a id="model"></a>`model` | str or None |  |  |
| <a id="protocol"></a>`protocol` | str or None |  |  |
| <a id="resource_name"></a>`resource_name` | str or None |  |  |
| <a id="role"></a>`role` | str | required |  |
| <a id="serial_number"></a>`serial_number` | str or None |  |  |

### `MeasurementView`

A single measurement.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="characteristic"></a>`characteristic` | str or None |  |  |
| <a id="fixture_connection"></a>`fixture_connection` | str or None |  |  |
| <a id="inputs"></a>`inputs` | dict[str, Any] | `{}` |  |
| <a id="instrument_channel"></a>`instrument_channel` | str or None |  |  |
| <a id="instrument_role"></a>`instrument_role` | str or None |  |  |
| <a id="limit_comparator"></a>`limit_comparator` | str or None |  |  |
| <a id="limit_high"></a>`limit_high` | float or None |  |  |
| <a id="limit_low"></a>`limit_low` | float or None |  |  |
| <a id="limit_nominal"></a>`limit_nominal` | float or None |  |  |
| <a id="measurement_name"></a>`measurement_name` | str | required |  |
| <a id="measurement_outcome"></a>`measurement_outcome` | str or None |  |  |
| <a id="measurement_timestamp"></a>`measurement_timestamp` | datetime or None |  |  |
| <a id="measurement_unit"></a>`measurement_unit` | str or None |  |  |
| <a id="measurement_value"></a>`measurement_value` | float or None |  |  |
| <a id="outputs"></a>`outputs` | dict[str, Any] | `{}` |  |
| <a id="spec_ref"></a>`spec_ref` | str or None |  |  |
| <a id="uut_pin"></a>`uut_pin` | str or None |  |  |
| <a id="vector_index"></a>`vector_index` | int or None |  |  |
| <a id="vector_retry"></a>`vector_retry` | int or None |  |  |

## Step

See [Step records](../data/step-records.md).

### `StepRow`

One row from the `steps` table — full denormalized run + step context.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="steprow-duration_s"></a>`duration_s` | float or None |  |  |
| <a id="steprow-ended_at"></a>`ended_at` | datetime or None |  |  |
| <a id="steprow-file_path"></a>`file_path` | str or None |  |  |
| <a id="steprow-inputs"></a>`inputs` | dict[str, Any] | `{}` |  |
| <a id="markers"></a>`markers` | str or None |  |  |
| <a id="measurement_count"></a>`measurement_count` | int or None |  |  |
| <a id="steprow-message"></a>`message` | str or None |  |  |
| <a id="steprow-outcome"></a>`outcome` | str or None |  |  |
| <a id="steprow-outputs"></a>`outputs` | dict[str, Any] | `{}` |  |
| <a id="parent_path"></a>`parent_path` | str or None |  |  |
| <a id="steprow-run_id"></a>`run_id` | str or None |  |  |
| <a id="steprow-session_id"></a>`session_id` | str or None |  |  |
| <a id="steprow-site_index"></a>`site_index` | int or None |  |  |
| <a id="steprow-site_name"></a>`site_name` | str or None |  |  |
| <a id="steprow-started_at"></a>`started_at` | datetime or None |  |  |
| <a id="steprow-station_definition"></a>`station_definition` | str or None |  |  |
| <a id="steprow-step_index"></a>`step_index` | int or None |  |  |
| <a id="steprow-step_name"></a>`step_name` | str or None |  |  |
| <a id="steprow-step_path"></a>`step_path` | str or None |  |  |
| <a id="steprow-step_retry"></a>`step_retry` | int or None |  |  |
| <a id="steprow-step_section"></a>`step_section` | str or None |  |  |
| <a id="step_target"></a>`step_target` | str or None |  |  |
| <a id="step_type"></a>`step_type` | str or None |  |  |
| <a id="steprow-uut_serial_number"></a>`uut_serial_number` | str or None |  |  |
| <a id="steprow-vector_index"></a>`vector_index` | int or None |  |  |
| <a id="steprow-vector_outer_index"></a>`vector_outer_index` | int or None |  |  |
| <a id="steprow-vector_retry"></a>`vector_retry` | int or None |  |  |

### `StepNode`

One node in a hierarchical step tree, built from `step_path`.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="children"></a>`children` | list[[StepNode](#stepnode)] | `[]` |  |
| <a id="step"></a>`step` | [StepRow](#steprow) | required |  |
| <a id="vectors"></a>`vectors` | list[[StepRow](#steprow)] | `[]` |  |

## Measurement

See [Measurements](../tests/measurements.md).

### `MeasurementRow`

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="measurementrow-characteristic"></a>`characteristic` | str or None |  |  |
| <a id="measurementrow-env_fingerprint"></a>`env_fingerprint` | str or None |  |  |
| <a id="measurementrow-file_path"></a>`file_path` | str or None |  |  |
| <a id="measurementrow-fixture_connection"></a>`fixture_connection` | str or None |  |  |
| <a id="measurementrow-fixture_definition"></a>`fixture_definition` | str or None |  |  |
| <a id="measurementrow-fixture_manufacturer"></a>`fixture_manufacturer` | str or None |  |  |
| <a id="measurementrow-fixture_model"></a>`fixture_model` | str or None |  |  |
| <a id="measurementrow-fixture_serial_number"></a>`fixture_serial_number` | str or None |  |  |
| <a id="measurementrow-git_branch"></a>`git_branch` | str or None |  |  |
| <a id="measurementrow-git_commit"></a>`git_commit` | str or None |  |  |
| <a id="measurementrow-git_remote"></a>`git_remote` | str or None |  |  |
| <a id="index"></a>`index` | int or None |  |  |
| <a id="measurementrow-instrument_channel"></a>`instrument_channel` | str or None |  |  |
| <a id="measurementrow-instrument_role"></a>`instrument_role` | str or None |  |  |
| <a id="measurementrow-limit_comparator"></a>`limit_comparator` | str or None |  |  |
| <a id="measurementrow-limit_high"></a>`limit_high` | float or None |  |  |
| <a id="measurementrow-limit_low"></a>`limit_low` | float or None |  |  |
| <a id="measurementrow-limit_nominal"></a>`limit_nominal` | float or None |  |  |
| <a id="measurementrow-measurement_name"></a>`measurement_name` | str or None |  |  |
| <a id="measurementrow-measurement_outcome"></a>`measurement_outcome` | str or None |  |  |
| <a id="measurementrow-measurement_timestamp"></a>`measurement_timestamp` | datetime or None |  |  |
| <a id="measurementrow-measurement_unit"></a>`measurement_unit` | str or None |  |  |
| <a id="measurementrow-measurement_value"></a>`measurement_value` | float or None |  |  |
| <a id="measurementrow-operator_id"></a>`operator_id` | str or None |  |  |
| <a id="measurementrow-operator_name"></a>`operator_name` | str or None |  |  |
| <a id="ordinal"></a>`ordinal` | int or None |  |  |
| <a id="measurementrow-part_definition"></a>`part_definition` | str or None |  |  |
| <a id="measurementrow-part_name"></a>`part_name` | str or None |  |  |
| <a id="measurementrow-part_revision"></a>`part_revision` | str or None |  |  |
| <a id="measurementrow-profile_id"></a>`profile_id` | str or None |  |  |
| <a id="measurementrow-project_name"></a>`project_name` | str or None |  |  |
| <a id="measurementrow-python_version"></a>`python_version` | str or None |  |  |
| <a id="run_ended_at"></a>`run_ended_at` | datetime or None |  |  |
| <a id="measurementrow-run_id"></a>`run_id` | str | required |  |
| <a id="run_outcome"></a>`run_outcome` | str or None |  |  |
| <a id="run_started_at"></a>`run_started_at` | datetime or None |  |  |
| <a id="measurementrow-sequence_id"></a>`sequence_id` | str or None |  |  |
| <a id="measurementrow-session_id"></a>`session_id` | str or None |  |  |
| <a id="measurementrow-site_index"></a>`site_index` | int or None |  |  |
| <a id="measurementrow-site_name"></a>`site_name` | str or None |  |  |
| <a id="measurementrow-spec_ref"></a>`spec_ref` | str or None |  |  |
| <a id="measurementrow-station_definition"></a>`station_definition` | str or None |  |  |
| <a id="measurementrow-station_hostname"></a>`station_hostname` | str or None |  |  |
| <a id="measurementrow-station_location"></a>`station_location` | str or None |  |  |
| <a id="measurementrow-station_manufacturer"></a>`station_manufacturer` | str or None |  |  |
| <a id="measurementrow-station_model"></a>`station_model` | str or None |  |  |
| <a id="measurementrow-station_name"></a>`station_name` | str or None |  |  |
| <a id="measurementrow-station_serial_number"></a>`station_serial_number` | str or None |  |  |
| <a id="measurementrow-station_timezone"></a>`station_timezone` | str or None |  |  |
| <a id="measurementrow-station_utc_offset_minutes"></a>`station_utc_offset_minutes` | int or None |  |  |
| <a id="step_ended_at"></a>`step_ended_at` | datetime or None |  |  |
| <a id="measurementrow-step_index"></a>`step_index` | int or None |  |  |
| <a id="measurementrow-step_name"></a>`step_name` | str or None |  |  |
| <a id="step_outcome"></a>`step_outcome` | str or None |  |  |
| <a id="measurementrow-step_path"></a>`step_path` | str or None |  |  |
| <a id="measurementrow-step_retry"></a>`step_retry` | int or None |  |  |
| <a id="measurementrow-step_section"></a>`step_section` | str or None |  |  |
| <a id="step_started_at"></a>`step_started_at` | datetime or None |  |  |
| <a id="measurementrow-test_phase"></a>`test_phase` | str or None |  |  |
| <a id="measurementrow-testerkit_version"></a>`testerkit_version` | str or None |  |  |
| <a id="measurementrow-uut_identity_source"></a>`uut_identity_source` | str or None |  |  |
| <a id="measurementrow-uut_lot_number"></a>`uut_lot_number` | str or None |  |  |
| <a id="measurementrow-uut_part_number"></a>`uut_part_number` | str or None |  |  |
| <a id="measurementrow-uut_pin"></a>`uut_pin` | str or None |  |  |
| <a id="measurementrow-uut_revision"></a>`uut_revision` | str or None |  |  |
| <a id="measurementrow-uut_serial_number"></a>`uut_serial_number` | str or None |  |  |
| <a id="measurementrow-vector_index"></a>`vector_index` | int or None |  |  |
| <a id="vector_outcome"></a>`vector_outcome` | str or None |  |  |
| <a id="measurementrow-vector_outer_index"></a>`vector_outer_index` | int or None |  |  |
| <a id="measurementrow-vector_retry"></a>`vector_retry` | int or None |  |  |

## Instrument record

See [Instruments](../stations/instruments.md).

### `InstrumentRecord`

Complete instrument record combining identity and calibration.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="calibration"></a>`calibration` | [CalibrationInfo](#calibrationinfo) |  | Calibration from the instrument's asset file. |
| <a id="declared_model"></a>`declared_model` | str or None |  | Model that the driver of a fixture's controller must report. |
| <a id="instrumentrecord-definition"></a>`definition` | str or None |  | Instrument definition of the role: its file name without `.yaml`. |
| <a id="instrumentrecord-driver"></a>`driver` | str or None |  | Import path of the driver. |
| <a id="identity_reported"></a>`identity_reported` | bool | `false` | True when the instrument reported who it is. |
| <a id="info"></a>`info` | [InstrumentInfo](#instrumentinfo) |  | What the instrument reported about itself. |
| <a id="instrumentrecord-mocked"></a>`mocked` | bool | `false` | True when a mock was used in place of the instrument. |
| <a id="instrumentrecord-protocol"></a>`protocol` | str | `visa` | How the instrument is connected, such as `visa` or `serial`. |
| <a id="reported_cal_due"></a>`reported_cal_due` | date or None |  | Date on which the calibration expires, as the driver reported it. |
| <a id="instrumentrecord-resource_name"></a>`resource_name` | str | required | Address of the instrument. |
| <a id="instrumentrecord-role"></a>`role` | str | required | Role of the instrument on the station, such as `dmm`. |
| <a id="instrumentrecord-serial_number"></a>`serial_number` | str or None |  | Serial number of the unit that must answer at the address. |

### `InstrumentInfo`

Instrument identity queried from device.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="instrumentinfo-firmware"></a>`firmware` | str or None |  | Firmware version that the instrument reported. |
| <a id="instrumentinfo-manufacturer"></a>`manufacturer` | str or None |  | Manufacturer that the instrument reported. |
| <a id="instrumentinfo-model"></a>`model` | str or None |  | Model that the instrument reported. |
| <a id="serial"></a>`serial` | str or None |  | Serial number that the instrument reported. |

### `CalibrationInfo`

Calibration status from configuration.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="certificate"></a>`certificate` | str or None |  | Number or name of the calibration certificate. |
| <a id="due_date"></a>`due_date` | date or None |  | Date on which the calibration expires. |
| <a id="lab"></a>`lab` | str or None |  | Laboratory that did the calibration. |
| <a id="last_cal"></a>`last_cal` | date or None |  | Date of the last calibration. |
<!-- GENERATED:data-models:end -->
