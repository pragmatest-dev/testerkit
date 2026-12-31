# Data models

The fields of the objects the API returns.

<!-- GENERATED:data-models:start -->
## Run

See [Runs](../runs/runs.md).

### `RunRow`

One row from the `runs` table — denormalized run-level summary.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="config_hash"></a>`config_hash` | str or None |  | Checksum of the configuration that the run used; two runs with the same one had the same configuration. |
| <a id="ended_at"></a>`ended_at` | datetime or None |  | When the run ended, in UTC; empty until then. |
| <a id="env_fingerprint"></a>`env_fingerprint` | str or None |  | Checksum of the installed packages' lock file. |
| <a id="file_path"></a>`file_path` | str or None |  | Path of the run's file. |
| <a id="fixture_definition"></a>`fixture_definition` | str or None |  | Fixture definition that the run used: its file name in `fixtures/` without `.yaml`. |
| <a id="fixture_manufacturer"></a>`fixture_manufacturer` | str or None |  | Manufacturer of the fixture. |
| <a id="fixture_model"></a>`fixture_model` | str or None |  | Model of the fixture. |
| <a id="fixture_serial_number"></a>`fixture_serial_number` | str or None |  | Serial number of the fixture. |
| <a id="git_branch"></a>`git_branch` | str or None |  | Git branch of the project. |
| <a id="git_commit"></a>`git_commit` | str or None |  | Git commit of the project; `-dirty` at the end means that files had changes that were not committed. |
| <a id="git_remote"></a>`git_remote` | str or None |  | Address of the project's git repository. |
| <a id="machine_id"></a>`machine_id` | str or None |  | Random id of the computer, the same for all its projects. |
| <a id="message"></a>`message` | str or None |  | Why the run ended early; empty for a normal end. |
| <a id="num_measurements"></a>`num_measurements` | int or None |  | Number of measurements in the run. |
| <a id="num_steps"></a>`num_steps` | int or None |  | Number of recorded steps in the run; each retry counts. |
| <a id="operator_id"></a>`operator_id` | str or None |  | Who ran the test, such as a login name or badge number. |
| <a id="operator_name"></a>`operator_name` | str or None |  | Name of the operator. |
| <a id="outcome"></a>`outcome` | str or None |  | Result of the run: `passed`, `failed`, `errored`, `skipped`, `done`, `terminated` or `aborted`; empty while it is running. |
| <a id="part_definition"></a>`part_definition` | str or None |  | Part definition that the run used: its file name in `parts/` without `.yaml`. |
| <a id="part_name"></a>`part_name` | str or None |  | Name of the part. |
| <a id="part_revision"></a>`part_revision` | str or None |  | Revision in the part's file. |
| <a id="profile_id"></a>`profile_id` | str or None |  | Profile that the run used; empty without one. |
| <a id="project_name"></a>`project_name` | str or None |  | Name of the project. |
| <a id="python_version"></a>`python_version` | str or None |  | Version of Python. |
| <a id="run_config_uri"></a>`run_config_uri` | str or None |  | Address of the `run_config.yaml` that the run saved. |
| <a id="run_id"></a>`run_id` | str or None |  | Id of the run. |
| <a id="run_rehearsal"></a>`run_rehearsal` | bool or None |  | True for a rehearsal; empty for every other run. |
| <a id="sequence_id"></a>`sequence_id` | str or None |  | Sequence that the run used; empty without one. |
| <a id="session_id"></a>`session_id` | str or None |  | Id of the session that the run belongs to. |
| <a id="site_index"></a>`site_index` | int or None |  | Number of the site, counted from 0. |
| <a id="site_name"></a>`site_name` | str or None |  | Name of the site, if the fixture gives one. |
| <a id="started_at"></a>`started_at` | datetime or None |  | When the run started, in UTC. |
| <a id="station_definition"></a>`station_definition` | str or None |  | Station definition that the run used: its file name in `stations/` without `.yaml`. |
| <a id="station_hostname"></a>`station_hostname` | str or None |  | Network name of the station's computer. |
| <a id="station_location"></a>`station_location` | str or None |  | Where the station is. |
| <a id="station_manufacturer"></a>`station_manufacturer` | str or None |  | Manufacturer of the station. |
| <a id="station_model"></a>`station_model` | str or None |  | Model of the station. |
| <a id="station_name"></a>`station_name` | str or None |  | Name of the station. |
| <a id="station_serial_number"></a>`station_serial_number` | str or None |  | Serial number of the station. |
| <a id="station_timezone"></a>`station_timezone` | str or None |  | Name of the station's time zone, such as `America/Los_Angeles`. |
| <a id="station_utc_offset_minutes"></a>`station_utc_offset_minutes` | int or None |  | Local time of the station at the start of the run, in minutes ahead of UTC; negative west of it. |
| <a id="test_phase"></a>`test_phase` | str or None |  | Phase of the run, such as `development` or `production`. |
| <a id="testerkit_version"></a>`testerkit_version` | str or None |  | Version of TesterKit. |
| <a id="uut_identity_source"></a>`uut_identity_source` | str or None |  | Where the serial number and part number came from: `reported` by the unit, `entered` by a person or `config`; in a run that an AI agent started, a number that the agent sent is `agent` or `agent_relayed` instead of `entered`. |
| <a id="uut_lot_number"></a>`uut_lot_number` | str or None |  | Lot number of the unit. |
| <a id="uut_part_number"></a>`uut_part_number` | str or None |  | Part number of the unit. |
| <a id="uut_revision"></a>`uut_revision` | str or None |  | Revision of the unit. |
| <a id="uut_serial_number"></a>`uut_serial_number` | str or None |  | Serial number of the unit. |

### `RunView`

A complete test run with nested steps, instruments, and measurements.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="runview-ended_at"></a>`ended_at` | datetime or None |  | When the run ended, in UTC; empty until then. |
| <a id="runview-fixture_definition"></a>`fixture_definition` | str or None |  | Fixture definition that the run used: its file name in `fixtures/` without `.yaml`. |
| <a id="runview-message"></a>`message` | str or None |  | Why the run ended early; empty for a normal end. |
| <a id="runview-outcome"></a>`outcome` | str or None |  | Result of the run: `passed`, `failed`, `errored`, `skipped`, `done`, `terminated` or `aborted`; empty while it is running. |
| <a id="runview-part_definition"></a>`part_definition` | str or None |  | Part definition that the run used: its file name in `parts/` without `.yaml`. |
| <a id="runview-profile_id"></a>`profile_id` | str or None |  | Profile that the run used; empty without one. |
| <a id="runview-run_id"></a>`run_id` | str | required | Id of the run. |
| <a id="runview-run_rehearsal"></a>`run_rehearsal` | bool or None |  | True for a rehearsal; empty for every other run. |
| <a id="runview-sequence_id"></a>`sequence_id` | str or None |  | Sequence that the run used; empty without one. |
| <a id="runview-session_id"></a>`session_id` | str or None |  | Id of the session that the run belongs to. |
| <a id="runview-started_at"></a>`started_at` | datetime or None |  | When the run started, in UTC. |
| <a id="runview-station_definition"></a>`station_definition` | str or None |  | Station definition that the run used: its file name in `stations/` without `.yaml`. |
| <a id="steps"></a>`steps` | list[[StepView](#stepview)] | `[]` | Steps of the run, in order. |
| <a id="runview-test_phase"></a>`test_phase` | str or None |  | Phase of the run, such as `development` or `production`. |
| <a id="runview-uut_part_number"></a>`uut_part_number` | str or None |  | Part number of the unit. |
| <a id="runview-uut_serial_number"></a>`uut_serial_number` | str or None |  | Serial number of the unit. |
| <a id="warnings"></a>`warnings` | list[[RunWarning](#runwarning)] | `[]` | Warnings of TesterKit during the run, oldest first. |

### `StepView`

A test step with its instruments and measurements.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="duration_seconds"></a>`duration_seconds` | float or None |  | Duration in seconds. |
| <a id="stepview-ended_at"></a>`ended_at` | datetime or None |  | When the step ended, in UTC. |
| <a id="instruments"></a>`instruments` | list[[InstrumentView](#instrumentview)] | `[]` | Instruments that the step used. |
| <a id="measurements"></a>`measurements` | list[[MeasurementView](#measurementview)] | `[]` | Measurements of the step. |
| <a id="stepview-message"></a>`message` | str or None |  | Reason for the result, such as the text of an error or why the step was skipped; empty when there is none. |
| <a id="stepview-outcome"></a>`outcome` | str or None |  | Result of the step. |
| <a id="stepview-started_at"></a>`started_at` | datetime or None |  | When the step started, in UTC. |
| <a id="step_index"></a>`step_index` | int | required | Position of the step in the run, counted from 0. |
| <a id="step_name"></a>`step_name` | str | required | Name of the step. |
| <a id="step_path"></a>`step_path` | str |  | Path of the step: the names of the steps around it and its own, joined with `/`. |
| <a id="step_retry"></a>`step_retry` | int | `0` | Attempt of the step: 0 for the first one, 1 for the first retry. |
| <a id="step_section"></a>`step_section` | str or None |  | Part of the sequence that the step belongs to: `setup`, `main` (the `steps` list) or `cleanup`; empty without a sequence. |
| <a id="step_target"></a>`step_target` | str or None |  | What the step runs, such as a test function with its file. |
| <a id="vector_outer_index"></a>`vector_outer_index` | int or None |  | Number of the enclosing step's vector, when that step is repeated with several values. |

### `RunWarning`

A warning of TesterKit during a run (the run's `warning.raised` events).

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="runwarning-message"></a>`message` | str | required | Text of the warning. |
| <a id="runwarning-step_index"></a>`step_index` | int or None |  | Position of the step in the run, counted from 0; empty outside a step. |
| <a id="runwarning-step_path"></a>`step_path` | str or None |  | Path of the step that it belongs to; empty outside a step. |

### `InstrumentView`

An instrument as connected during a test step.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="cal_certificate"></a>`cal_certificate` | str or None |  | Number or name of the calibration certificate. |
| <a id="cal_due"></a>`cal_due` | str or None |  | Date on which the calibration expires. |
| <a id="cal_lab"></a>`cal_lab` | str or None |  | Laboratory that did the calibration. |
| <a id="cal_last"></a>`cal_last` | str or None |  | Date of the last calibration. |
| <a id="cal_source"></a>`cal_source` | str or None |  | Where the calibration date came from: `reported` by the instrument, `config` or `none`. |
| <a id="connected"></a>`connected` | bool | `false` | True after the instrument was connected; false for the entry at the start of the run. |
| <a id="definition"></a>`definition` | str or None |  | Instrument definition of the role. |
| <a id="driver"></a>`driver` | str or None |  | Import path of the driver. |
| <a id="firmware"></a>`firmware` | str or None |  | Firmware version of the instrument. |
| <a id="identity_source"></a>`identity_source` | str or None |  | Where the serial number came from: `reported` by the instrument, `config` or `none`. |
| <a id="manufacturer"></a>`manufacturer` | str or None |  | Manufacturer of the instrument. |
| <a id="mocked"></a>`mocked` | bool | `false` | True when a mock was used in place of the instrument. |
| <a id="model"></a>`model` | str or None |  | Model of the instrument. |
| <a id="protocol"></a>`protocol` | str or None |  | How the instrument is connected, such as `visa` or `serial`. |
| <a id="resource_name"></a>`resource_name` | str or None |  | Address of the instrument. |
| <a id="role"></a>`role` | str | required | Role of the instrument on the station, such as `dmm`. |
| <a id="serial_number"></a>`serial_number` | str or None |  | Serial number of the instrument. |

### `MeasurementView`

A single measurement.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="characteristic"></a>`characteristic` | str or None |  | Characteristic of the part that was measured. |
| <a id="fixture_connection"></a>`fixture_connection` | str or None |  | Connection of the fixture that was used. |
| <a id="inputs"></a>`inputs` | dict[str, Any] | `{}` | Conditions and other inputs, by name. |
| <a id="instrument_channel"></a>`instrument_channel` | str or None |  | Channel of the instrument. |
| <a id="instrument_role"></a>`instrument_role` | str or None |  | Role of the instrument on the station, such as `dmm`. |
| <a id="limit_comparator"></a>`limit_comparator` | str or None |  | How the value is compared with the limit, such as `GELE`. |
| <a id="limit_high"></a>`limit_high` | float or None |  | Highest value that passes. |
| <a id="limit_low"></a>`limit_low` | float or None |  | Lowest value that passes. |
| <a id="limit_nominal"></a>`limit_nominal` | float or None |  | Expected value. |
| <a id="measured_at"></a>`measured_at` | datetime or None |  | When the value was read, in UTC. |
| <a id="measurement_name"></a>`measurement_name` | str | required | Name of the measurement. |
| <a id="measurement_outcome"></a>`measurement_outcome` | str or None |  | Result of the measurement; `done` means that no limit was checked. |
| <a id="measurement_unit"></a>`measurement_unit` | str or None |  | Unit of the value. |
| <a id="measurement_value"></a>`measurement_value` | float or None |  | Value that was read. |
| <a id="outputs"></a>`outputs` | dict[str, Any] | `{}` | Values that the test recorded without judging them, by name. |
| <a id="spec_ref"></a>`spec_ref` | str or None |  | Where the limit stands in the specification. |
| <a id="uut_pin"></a>`uut_pin` | str or None |  | Pin of the unit where the value was read. |
| <a id="vector_index"></a>`vector_index` | int or None |  | Number of the vector within the step, counted from 0. |
| <a id="vector_retry"></a>`vector_retry` | int or None |  | Attempt of the vector: 0 for the first one, 1 for the first retry. |

## Step

See [Step records](../data/step-records.md).

### `StepRow`

One row from the `steps` table — full denormalized run + step context.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="steprow-duration_seconds"></a>`duration_seconds` | float or None |  | Duration in seconds. |
| <a id="steprow-ended_at"></a>`ended_at` | datetime or None |  | When it ended, in UTC; empty until then. |
| <a id="steprow-file_path"></a>`file_path` | str or None |  | Path of the run's file. |
| <a id="steprow-inputs"></a>`inputs` | dict[str, Any] | `{}` | Conditions and other inputs, by name. |
| <a id="markers"></a>`markers` | str or None |  | Names of the `pytest` marks on the test. |
| <a id="measurement_count"></a>`measurement_count` | int or None |  | Number of measurements in the step or vector. |
| <a id="steprow-message"></a>`message` | str or None |  | Reason for the result, such as the text of an error or why the step was skipped; empty when there is none. |
| <a id="steprow-outcome"></a>`outcome` | str or None |  | Result of the step or vector. |
| <a id="steprow-outputs"></a>`outputs` | dict[str, Any] | `{}` | Values that the test recorded without judging them, by name. |
| <a id="parent_path"></a>`parent_path` | str or None |  | Path of the step that this one belongs to. |
| <a id="steprow-run_id"></a>`run_id` | str or None |  | Id of the run. |
| <a id="steprow-session_id"></a>`session_id` | str or None |  | Id of the session that the run belongs to. |
| <a id="steprow-site_index"></a>`site_index` | int or None |  | Number of the site, counted from 0. |
| <a id="steprow-site_name"></a>`site_name` | str or None |  | Name of the site, if the fixture gives one. |
| <a id="steprow-started_at"></a>`started_at` | datetime or None |  | When it started, in UTC. |
| <a id="steprow-station_definition"></a>`station_definition` | str or None |  | Station definition that the run used: its file name in `stations/` without `.yaml`. |
| <a id="steprow-step_index"></a>`step_index` | int or None |  | Position of the step in the run, counted from 0. |
| <a id="steprow-step_name"></a>`step_name` | str or None |  | Name of the step. |
| <a id="steprow-step_path"></a>`step_path` | str or None |  | Path of the step: the names of the steps around it and its own, joined with `/`. |
| <a id="steprow-step_retry"></a>`step_retry` | int or None |  | Attempt of the step: 0 for the first one, 1 for the first retry. |
| <a id="steprow-step_section"></a>`step_section` | str or None |  | Part of the sequence that the step belongs to: `setup`, `main` (the `steps` list) or `cleanup`; empty without a sequence. |
| <a id="steprow-step_target"></a>`step_target` | str or None |  | What the step runs: a test function, a sequence or the text of a prompt. |
| <a id="step_type"></a>`step_type` | str or None |  | Kind of step: `test`, `action`, `prompt` or `sequence`. |
| <a id="steprow-uut_serial_number"></a>`uut_serial_number` | str or None |  | Serial number of the unit. |
| <a id="steprow-vector_index"></a>`vector_index` | int or None |  | Number of the vector within the step, counted from 0; empty for the step itself. |
| <a id="steprow-vector_outer_index"></a>`vector_outer_index` | int or None |  | Number of the enclosing step's vector, when that step is repeated with several values. |
| <a id="steprow-vector_retry"></a>`vector_retry` | int or None |  | Attempt of the vector: 0 for the first one, 1 for the first retry. |

### `StepNode`

One node in a hierarchical step tree, built from `step_path`.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="children"></a>`children` | list[[StepNode](#stepnode)] | `[]` | Steps that belong to this one. |
| <a id="step"></a>`step` | [StepRow](#steprow) | required | The step itself. |
| <a id="vectors"></a>`vectors` | list[[StepRow](#steprow)] | `[]` | Vectors of the step, in order. |

## Measurement

See [Measurements](../tests/measurements.md).

### `MeasurementRow`

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="measurementrow-characteristic"></a>`characteristic` | str or None |  | Characteristic of the part that was measured. |
| <a id="measurementrow-env_fingerprint"></a>`env_fingerprint` | str or None |  | Checksum of the installed packages' lock file. |
| <a id="measurementrow-file_path"></a>`file_path` | str or None |  | Path of the run's file. |
| <a id="measurementrow-fixture_connection"></a>`fixture_connection` | str or None |  | Connection of the fixture that was used. |
| <a id="measurementrow-fixture_definition"></a>`fixture_definition` | str or None |  | Fixture definition that the run used: its file name in `fixtures/` without `.yaml`. |
| <a id="measurementrow-fixture_manufacturer"></a>`fixture_manufacturer` | str or None |  | Manufacturer of the fixture. |
| <a id="measurementrow-fixture_model"></a>`fixture_model` | str or None |  | Model of the fixture. |
| <a id="measurementrow-fixture_serial_number"></a>`fixture_serial_number` | str or None |  | Serial number of the fixture. |
| <a id="measurementrow-git_branch"></a>`git_branch` | str or None |  | Git branch of the project. |
| <a id="measurementrow-git_commit"></a>`git_commit` | str or None |  | Git commit of the project; `-dirty` at the end means that files had changes that were not committed. |
| <a id="measurementrow-git_remote"></a>`git_remote` | str or None |  | Address of the project's git repository. |
| <a id="index"></a>`index` | int or None |  | Which reading of this measurement name in the run it is, counted from 0; a retry keeps the number. |
| <a id="measurementrow-instrument_channel"></a>`instrument_channel` | str or None |  | Channel of the instrument. |
| <a id="measurementrow-instrument_role"></a>`instrument_role` | str or None |  | Role of the instrument on the station, such as `dmm`. |
| <a id="measurementrow-limit_comparator"></a>`limit_comparator` | str or None |  | How the value is compared with the limit, such as `GELE`. |
| <a id="measurementrow-limit_high"></a>`limit_high` | float or None |  | Highest value that passes. |
| <a id="measurementrow-limit_low"></a>`limit_low` | float or None |  | Lowest value that passes. |
| <a id="measurementrow-limit_nominal"></a>`limit_nominal` | float or None |  | Expected value. |
| <a id="measurementrow-measured_at"></a>`measured_at` | datetime or None |  | When the value was read, in UTC. |
| <a id="measurementrow-measurement_name"></a>`measurement_name` | str or None |  | Name of the measurement. |
| <a id="measurementrow-measurement_outcome"></a>`measurement_outcome` | str or None |  | Result of the measurement; `done` means that no limit was checked. |
| <a id="measurementrow-measurement_unit"></a>`measurement_unit` | str or None |  | Unit of the value. |
| <a id="measurementrow-measurement_value"></a>`measurement_value` | float or None |  | Value that was read. |
| <a id="measurementrow-operator_id"></a>`operator_id` | str or None |  | Who ran the test, such as a login name or badge number. |
| <a id="measurementrow-operator_name"></a>`operator_name` | str or None |  | Name of the operator. |
| <a id="ordinal"></a>`ordinal` | int or None |  | Position among the measurements of the same record, counted from 0. |
| <a id="measurementrow-part_definition"></a>`part_definition` | str or None |  | Part definition that the run used: its file name in `parts/` without `.yaml`. |
| <a id="measurementrow-part_name"></a>`part_name` | str or None |  | Name of the part. |
| <a id="measurementrow-part_revision"></a>`part_revision` | str or None |  | Revision in the part's file. |
| <a id="measurementrow-profile_id"></a>`profile_id` | str or None |  | Profile that the run used; empty without one. |
| <a id="measurementrow-project_name"></a>`project_name` | str or None |  | Name of the project. |
| <a id="measurementrow-python_version"></a>`python_version` | str or None |  | Version of Python. |
| <a id="run_ended_at"></a>`run_ended_at` | datetime or None |  | When the run ended, in UTC. |
| <a id="measurementrow-run_id"></a>`run_id` | str | required | Id of the run. |
| <a id="run_outcome"></a>`run_outcome` | str or None |  | Result of the run. |
| <a id="measurementrow-run_rehearsal"></a>`run_rehearsal` | bool or None |  | True for a rehearsal; empty for every other run. |
| <a id="run_started_at"></a>`run_started_at` | datetime or None |  | When the run started, in UTC. |
| <a id="measurementrow-sequence_id"></a>`sequence_id` | str or None |  | Sequence that the run used; empty without one. |
| <a id="measurementrow-session_id"></a>`session_id` | str or None |  | Id of the session that the run belongs to. |
| <a id="measurementrow-site_index"></a>`site_index` | int or None |  | Number of the site, counted from 0. |
| <a id="measurementrow-site_name"></a>`site_name` | str or None |  | Name of the site, if the fixture gives one. |
| <a id="measurementrow-spec_ref"></a>`spec_ref` | str or None |  | Where the limit stands in the specification. |
| <a id="measurementrow-station_definition"></a>`station_definition` | str or None |  | Station definition that the run used: its file name in `stations/` without `.yaml`. |
| <a id="measurementrow-station_hostname"></a>`station_hostname` | str or None |  | Network name of the station's computer. |
| <a id="measurementrow-station_location"></a>`station_location` | str or None |  | Where the station is. |
| <a id="measurementrow-station_manufacturer"></a>`station_manufacturer` | str or None |  | Manufacturer of the station. |
| <a id="measurementrow-station_model"></a>`station_model` | str or None |  | Model of the station. |
| <a id="measurementrow-station_name"></a>`station_name` | str or None |  | Name of the station. |
| <a id="measurementrow-station_serial_number"></a>`station_serial_number` | str or None |  | Serial number of the station. |
| <a id="measurementrow-station_timezone"></a>`station_timezone` | str or None |  | Name of the station's time zone, such as `America/Los_Angeles`. |
| <a id="measurementrow-station_utc_offset_minutes"></a>`station_utc_offset_minutes` | int or None |  | Local time of the station at the start of the run, in minutes ahead of UTC; negative west of it. |
| <a id="step_ended_at"></a>`step_ended_at` | datetime or None |  | When the step ended, in UTC. |
| <a id="measurementrow-step_index"></a>`step_index` | int or None |  | Position of the step in the run, counted from 0. |
| <a id="measurementrow-step_name"></a>`step_name` | str or None |  | Name of the step. |
| <a id="step_outcome"></a>`step_outcome` | str or None |  | Result of the step. |
| <a id="measurementrow-step_path"></a>`step_path` | str or None |  | Path of the step: the names of the steps around it and its own, joined with `/`. |
| <a id="measurementrow-step_retry"></a>`step_retry` | int or None |  | Attempt of the step: 0 for the first one, 1 for the first retry. |
| <a id="measurementrow-step_section"></a>`step_section` | str or None |  | Part of the sequence that the step belongs to: `setup`, `main` (the `steps` list) or `cleanup`; empty without a sequence. |
| <a id="step_started_at"></a>`step_started_at` | datetime or None |  | When the step started, in UTC. |
| <a id="measurementrow-step_target"></a>`step_target` | str or None |  | What the step runs, such as a test function with its file. |
| <a id="measurementrow-test_phase"></a>`test_phase` | str or None |  | Phase of the run, such as `development` or `production`. |
| <a id="measurementrow-testerkit_version"></a>`testerkit_version` | str or None |  | Version of TesterKit. |
| <a id="measurementrow-uut_identity_source"></a>`uut_identity_source` | str or None |  | Where the serial number and part number came from: `reported` by the unit, `entered` by a person or `config`; in a run that an AI agent started, a number that the agent sent is `agent` or `agent_relayed` instead of `entered`. |
| <a id="measurementrow-uut_lot_number"></a>`uut_lot_number` | str or None |  | Lot number of the unit. |
| <a id="measurementrow-uut_part_number"></a>`uut_part_number` | str or None |  | Part number of the unit. |
| <a id="measurementrow-uut_pin"></a>`uut_pin` | str or None |  | Pin of the unit where the value was read. |
| <a id="measurementrow-uut_revision"></a>`uut_revision` | str or None |  | Revision of the unit. |
| <a id="measurementrow-uut_serial_number"></a>`uut_serial_number` | str or None |  | Serial number of the unit. |
| <a id="measurementrow-vector_index"></a>`vector_index` | int or None |  | Number of the vector within the step, counted from 0; empty for the step itself. |
| <a id="vector_outcome"></a>`vector_outcome` | str or None |  | Result of the vector. |
| <a id="measurementrow-vector_outer_index"></a>`vector_outer_index` | int or None |  | Number of the enclosing step's vector, when that step is repeated with several values. |
| <a id="measurementrow-vector_retry"></a>`vector_retry` | int or None |  | Attempt of the vector: 0 for the first one, 1 for the first retry. |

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
| <a id="due"></a>`due` | date or None |  | Date on which the calibration expires. |
| <a id="lab"></a>`lab` | str or None |  | Laboratory that did the calibration. |
| <a id="last"></a>`last` | date or None |  | Date of the last calibration. |
<!-- GENERATED:data-models:end -->
