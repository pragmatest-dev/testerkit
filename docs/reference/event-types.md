# Events

Every event type, what it carries, and the columns of an event file.

<!-- GENERATED:events:start -->
## Common fields

See [Events](../data/events.md).

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="derived"></a>`derived` | bool | `false` | True for an event that TesterKit added afterwards, such as the end of a session whose program died. |
| <a id="id"></a>`id` | UUID | set by TesterKit | Id of the event. |
| <a id="occurred_at"></a>`occurred_at` | datetime | set by TesterKit | When it happened, in UTC. |
| <a id="received_at"></a>`received_at` | datetime or None |  | When the event was saved, in UTC. |
| <a id="replicated"></a>`replicated` | bool | `false` | True for an event that was copied from another computer. |
| <a id="run_id"></a>`run_id` | UUID or None |  | Id of the run that the event belongs to; empty for an event outside a run. |
| <a id="session_id"></a>`session_id` | UUID | set by TesterKit | Id of the session that the event belongs to. |

## Session and run

See [Sessions](../data/sessions.md).

### `diagnostic.error`

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="details"></a>`details` | dict[str, Any] | `{}` | Further information, by name. |
| <a id="message"></a>`message` | str |  | Text of the message. |
| <a id="source"></a>`source` | str |  | Part of TesterKit that wrote the message. |

### `diagnostic.warning`

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="diagnosticwarning-details"></a>`details` | dict[str, Any] | `{}` | Further information, by name. |
| <a id="diagnosticwarning-message"></a>`message` | str |  | Text of the message. |
| <a id="diagnosticwarning-source"></a>`source` | str |  | Part of TesterKit that wrote the message. |

### `fixture.uut_scanned`

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="scan_source"></a>`scan_source` | str or None |  | Where the serial number was scanned. |
| <a id="uut_serial_number"></a>`uut_serial_number` | str | required | Serial number of the unit. |

### `run.ended`

Emitted at the end of a test run.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="input_source_methods"></a>`input_source_methods` | dict[str, str] | `{}` | Who or what gave each input, by name: `operator`, `agent_relayed`, `agent`, `auto_answer` or `config`; code wrote those that are not listed. |
| <a id="input_units"></a>`input_units` | dict[str, str] | `{}` | Units of the inputs, by name. |
| <a id="inputs"></a>`inputs` | dict[str, Any] | `{}` | Inputs of the run as a whole, by name. |
| <a id="runended-message"></a>`message` | str or None |  | Why the run ended early; empty for a normal end. |
| <a id="outcome"></a>`outcome` | str or None |  | Result of the run. |
| <a id="output_pins"></a>`output_pins` | dict[str, str] | `{}` | Pins of the unit where the outputs were read, by name. |
| <a id="output_source_methods"></a>`output_source_methods` | dict[str, str] | `{}` | Who or what gave each output, by name: `operator`, `agent_relayed`, `agent` or `auto_answer`; code wrote those that are not listed. |
| <a id="output_units"></a>`output_units` | dict[str, str] | `{}` | Units of the outputs, by name. |
| <a id="outputs"></a>`outputs` | dict[str, Any] | `{}` | Outputs of the run as a whole, by name. |

### `run.materialized`

Emitted by a materializer after a run's state has been written to a durable, query-optimized backend.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="destination"></a>`destination` | str | required | Where the run's file is; empty when none was written. |
| <a id="materialized_at"></a>`materialized_at` | datetime | set by TesterKit | When the run's file was written, in UTC. |
| <a id="materializer"></a>`materializer` | str | required | Format of the run's file, `parquet`, or why the run is not in the lists: `empty`, `unsaved` (no file could be written) or `refused` (the file could not be added). |
| <a id="row_counts"></a>`row_counts` | dict[str, int] or None |  | Number of rows in the file, by kind of record; not filled today. |

### `run.started`

Emitted once per test run.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="client"></a>`client` | str | set by TesterKit | Program that started the run. |
| <a id="config_hash"></a>`config_hash` | str or None |  | Checksum of the configuration that the run used; two runs with the same one had the same configuration. |
| <a id="environment_json"></a>`environment_json` | str or None |  | Versions of Python and TesterKit and the checksum of the installed packages, as JSON. |
| <a id="fixture_definition"></a>`fixture_definition` | str or None |  | Fixture definition that the run used: its file name in `fixtures/` without `.yaml`. |
| <a id="fixture_manufacturer"></a>`fixture_manufacturer` | str or None |  | Manufacturer of the fixture. |
| <a id="fixture_model"></a>`fixture_model` | str or None |  | Model of the fixture. |
| <a id="fixture_serial_number"></a>`fixture_serial_number` | str or None |  | Serial number of the fixture. |
| <a id="git_branch"></a>`git_branch` | str or None |  | Git branch of the project. |
| <a id="git_commit"></a>`git_commit` | str or None |  | Git commit of the project; `-dirty` at the end means that files had changes that were not committed. |
| <a id="git_remote"></a>`git_remote` | str or None |  | Address of the project's git repository. |
| <a id="machine_id"></a>`machine_id` | str or None |  | Random id of the computer, the same for all its projects. |
| <a id="operator_id"></a>`operator_id` | str or None |  | Who ran the test, such as a login name or badge number. |
| <a id="operator_name"></a>`operator_name` | str or None |  | Name of the operator. |
| <a id="part_definition"></a>`part_definition` | str or None |  | Part definition that the run used: its file name in `parts/` without `.yaml`. |
| <a id="part_name"></a>`part_name` | str or None |  | Name of the part. |
| <a id="part_revision"></a>`part_revision` | str or None |  | Revision in the part's file. |
| <a id="pid"></a>`pid` | int or None |  | Process number of the program. |
| <a id="profile_id"></a>`profile_id` | str or None |  | Profile that the run used; empty without one. |
| <a id="project_name"></a>`project_name` | str or None |  | Name of the project. |
| <a id="run_rehearsal"></a>`run_rehearsal` | bool or None |  | True for a rehearsal; empty for every other run. |
| <a id="sequence_id"></a>`sequence_id` | str or None |  | Sequence that the run used; empty without one. |
| <a id="site_index"></a>`site_index` | int | `0` | Number of the site, counted from 0. |
| <a id="site_name"></a>`site_name` | str or None |  | Name of the site, if the fixture gives one. |
| <a id="station_definition"></a>`station_definition` | str or None |  | Station definition that the run used; empty without a station file. |
| <a id="station_hostname"></a>`station_hostname` | str or None |  | Network name of the station's computer. |
| <a id="station_location"></a>`station_location` | str or None |  | Where the station is. |
| <a id="station_manufacturer"></a>`station_manufacturer` | str or None |  | Manufacturer of the station. |
| <a id="station_model"></a>`station_model` | str or None |  | Model of the station. |
| <a id="station_name"></a>`station_name` | str or None |  | Name of the station. |
| <a id="station_serial_number"></a>`station_serial_number` | str or None |  | Serial number of the station. |
| <a id="station_timezone"></a>`station_timezone` | str or None |  | Name of the station's time zone, such as `America/Los_Angeles`. |
| <a id="station_utc_offset_minutes"></a>`station_utc_offset_minutes` | int or None |  | Local time of the station at the start of the run, in minutes ahead of UTC; negative west of it. |
| <a id="test_phase"></a>`test_phase` | str or None |  | Phase of the run, such as `development` or `production`. |
| <a id="uut_identity_source"></a>`uut_identity_source` | str or None |  | Where the serial number and part number came from: `reported` by the unit, `entered` by a person or `config`; in a run that an AI agent started, a number that the agent sent is `agent` or `agent_relayed` instead of `entered`. |
| <a id="uut_lot_number"></a>`uut_lot_number` | str or None |  | Lot number of the unit. |
| <a id="uut_part_number"></a>`uut_part_number` | str or None |  | Part number of the unit. |
| <a id="uut_revision"></a>`uut_revision` | str or None |  | Revision of the unit. |
| <a id="runstarted-uut_serial_number"></a>`uut_serial_number` | str |  | Serial number of the unit. |

### `session.ended`

Emitted at the end of a session.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="reason"></a>`reason` | str or None |  | Why TesterKit closed the session; empty for a normal end. |

### `session.started`

Emitted once at the start of a session (interactive or test orchestrator).

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="abandon_grace_seconds"></a>`abandon_grace_seconds` | float or None |  | Further seconds before a lost session is closed. |
| <a id="abandon_reason"></a>`abandon_reason` | str or None |  | Reason that is saved when the session is closed because it was lost. |
| <a id="sessionstarted-client"></a>`client` | str | set by TesterKit | Program that opened the session. |
| <a id="sessionstarted-fixture_definition"></a>`fixture_definition` | str or None |  | Fixture definition of the session. |
| <a id="idle_lease_seconds"></a>`idle_lease_seconds` | float or None |  | Seconds without a sign of life after which the session counts as lost. |
| <a id="sessionstarted-machine_id"></a>`machine_id` | str or None |  | Random id of the computer, the same for all its projects. |
| <a id="sessionstarted-operator_id"></a>`operator_id` | str or None |  | Who ran the test, such as a login name or badge number. |
| <a id="sessionstarted-operator_name"></a>`operator_name` | str or None |  | Name of the operator. |
| <a id="sessionstarted-pid"></a>`pid` | int or None |  | Process number of the program. |
| <a id="process_uuid"></a>`process_uuid` | str or None |  | Random id of the process, because an operating system uses process numbers again. |
| <a id="session_type"></a>`session_type` | str | `test_run` | What opened the session: `test_run` for a run, `interactive` for a connection from a script. |
| <a id="site_count"></a>`site_count` | int | `1` | Number of sites that are tested at the same time. |
| <a id="site_names"></a>`site_names` | list[str or None] | `[]` | Names of the sites, in order. |
| <a id="sessionstarted-station_definition"></a>`station_definition` | str or None |  | Station definition of the session; empty without a station file. |
| <a id="sessionstarted-station_hostname"></a>`station_hostname` | str or None |  | Network name of the station's computer. |
| <a id="sessionstarted-station_location"></a>`station_location` | str or None |  | Where the station is. |
| <a id="sessionstarted-station_name"></a>`station_name` | str or None |  | Name of the station. |

### `site.completed`

Emitted when a UUT site finishes execution.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="error_message"></a>`error_message` | str or None |  | Why the site ended without a normal result. |
| <a id="sitecompleted-outcome"></a>`outcome` | str | required | Result of the site's run. |
| <a id="sitecompleted-site_index"></a>`site_index` | int | required | Number of the site, counted from 0. |
| <a id="sitecompleted-site_name"></a>`site_name` | str or None |  | Name of the site, if the fixture gives one. |

### `site.started`

Emitted when a UUT site begins execution.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="sitestarted-site_index"></a>`site_index` | int | required | Number of the site, counted from 0. |
| <a id="sitestarted-site_name"></a>`site_name` | str or None |  | Name of the site, if the fixture gives one. |
| <a id="sitestarted-uut_serial_number"></a>`uut_serial_number` | str | required | Serial number of the unit. |

### `sync.arrived`

Nothing emits this any more; it exists only to read older event logs.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="name"></a>`name` | str | required | Name of the point where the sites waited for each other. |
| <a id="syncarrived-site_index"></a>`site_index` | int | required | Number of the site, counted from 0. |

### `sync.release`

Nothing emits this any more; it exists only to read older event logs.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="syncrelease-name"></a>`name` | str | required | Name of the point where the sites waited for each other. |

## Steps and measurements

See [Step records](../data/step-records.md).

### `test.measurement`

A single measurement.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="characteristic"></a>`characteristic` | str or None |  | Characteristic of the part that was measured. |
| <a id="fixture_connection"></a>`fixture_connection` | str or None |  | Connection of the fixture that was used. |
| <a id="testmeasurement-inputs"></a>`inputs` | dict[str, Any] | `{}` | Conditions under which the value was read, by name. |
| <a id="instrument_channel"></a>`instrument_channel` | str or None |  | Channel of the instrument. |
| <a id="instrument_role"></a>`instrument_role` | str or None |  | Role of the instrument on the station, such as `dmm`. |
| <a id="limit_comparator"></a>`limit_comparator` | str or None |  | How the value is compared with the limit, such as `GELE`. |
| <a id="limit_high"></a>`limit_high` | float or None |  | Highest value that passes. |
| <a id="limit_low"></a>`limit_low` | float or None |  | Lowest value that passes. |
| <a id="limit_nominal"></a>`limit_nominal` | float or None |  | Expected value. |
| <a id="measurement_name"></a>`measurement_name` | str | required | Name of the measurement. |
| <a id="measurement_timestamp"></a>`measurement_timestamp` | datetime or None |  | When the value was read, in UTC. |
| <a id="testmeasurement-outcome"></a>`outcome` | str or None |  | Result of the measurement; `done` means that no limit was checked. |
| <a id="testmeasurement-outputs"></a>`outputs` | dict[str, Any] | `{}` | Values that the test had recorded without judging them, by name. |
| <a id="retry"></a>`retry` | int | `0` | Attempt of the vector: 0 for the first one, 1 for the first retry. |
| <a id="spec_ref"></a>`spec_ref` | str or None |  | Where the limit stands in the specification. |
| <a id="step_index"></a>`step_index` | int | required | Position of the step in the run, counted from 0. |
| <a id="step_name"></a>`step_name` | str | required | Name of the step. |
| <a id="step_path"></a>`step_path` | str |  | Path of the step: the names of the steps around it and its own, joined with `/`. |
| <a id="step_retry"></a>`step_retry` | int | `0` | Attempt of the step: 0 for the first one, 1 for the first retry. |
| <a id="unit"></a>`unit` | str or None |  | Unit of the value. |
| <a id="uut_pin"></a>`uut_pin` | str or None |  | Pin of the unit where the value was read. |
| <a id="value"></a>`value` | float or None |  | Value that was read. |
| <a id="vector_index"></a>`vector_index` | int or None |  | Number of the vector within the step, counted from 0; empty for a measurement outside a vector. |
| <a id="vector_outer_index"></a>`vector_outer_index` | int or None |  | Number of the enclosing step's vector, when that step is repeated with several values. |

### `test.observation`

Emitted by `Context.observe(key, value)`.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="level"></a>`level` | `run` or None |  | `run` for an output of the run as a whole; empty for one of the step. |
| <a id="testobservation-name"></a>`name` | str | required | Name of the output. |
| <a id="testobservation-retry"></a>`retry` | int | `0` | Attempt: 0 for the first one, 1 for the first retry. |
| <a id="source_method"></a>`source_method` | str or None |  | Who or what gave the value: `operator`, `agent_relayed`, `agent` or `auto_answer` for the answer of a prompt; empty when code wrote it. |
| <a id="testobservation-step_index"></a>`step_index` | int | `0` | Position of the step in the run, counted from 0. |
| <a id="testobservation-step_name"></a>`step_name` | str |  | Name of the step. |
| <a id="testobservation-step_path"></a>`step_path` | str |  | Path of the step: the names of the steps around it and its own, joined with `/`. |
| <a id="testobservation-unit"></a>`unit` | str or None |  | Unit of the value. |
| <a id="testobservation-uut_pin"></a>`uut_pin` | str or None |  | Pin of the unit where the value was read. |
| <a id="testobservation-value"></a>`value` | Any |  | Value of the output. |
| <a id="testobservation-vector_index"></a>`vector_index` | int or None |  | Number of the vector within the step, counted from 0; empty for an output outside a vector. |

### `test.step_ended`

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="teststep_ended-input_source_methods"></a>`input_source_methods` | dict[str, str] | `{}` | Who or what gave each input, by name: `operator`, `agent_relayed`, `agent`, `auto_answer` or `config`; code wrote those that are not listed. |
| <a id="teststep_ended-input_units"></a>`input_units` | dict[str, str] | `{}` | Units of the inputs, by name. |
| <a id="teststep_ended-inputs"></a>`inputs` | dict[str, Any] | `{}` | Conditions under which the step ran, by name. |
| <a id="teststep_ended-message"></a>`message` | str or None |  | Reason for the result, such as the text of an error; empty when there is none. |
| <a id="teststep_ended-outcome"></a>`outcome` | str or None |  | Result of the step; empty when the step recorded none. |
| <a id="teststep_ended-output_pins"></a>`output_pins` | dict[str, str] | `{}` | Pins of the unit where the outputs were read, by name. |
| <a id="teststep_ended-output_source_methods"></a>`output_source_methods` | dict[str, str] | `{}` | Who or what gave each output, by name: `operator`, `agent_relayed`, `agent` or `auto_answer`; code wrote those that are not listed. |
| <a id="teststep_ended-output_units"></a>`output_units` | dict[str, str] | `{}` | Units of the outputs, by name. |
| <a id="teststep_ended-outputs"></a>`outputs` | dict[str, Any] | `{}` | Values that the test recorded without judging them, by name. |
| <a id="teststep_ended-retry"></a>`retry` | int | `0` | Attempt of the step: 0 for the first one, 1 for the first retry. |
| <a id="teststep_ended-step_index"></a>`step_index` | int | required | Position of the step in the run, counted from 0. |
| <a id="teststep_ended-step_name"></a>`step_name` | str | required | Name of the step. |
| <a id="teststep_ended-step_path"></a>`step_path` | str |  | Path of the step: the names of the steps around it and its own, joined with `/`. |
| <a id="step_section"></a>`step_section` | str or None |  | Part of the sequence that the step belongs to: `setup`, `main` (the `steps` list) or `cleanup`; empty without a sequence. |
| <a id="step_target"></a>`step_target` | str or None |  | What the step runs: a test function, a sequence or the text of a prompt. |
| <a id="step_type"></a>`step_type` | str or None |  | Kind of step: `test`, `action`, `prompt` or `sequence`. |
| <a id="teststep_ended-vector_index"></a>`vector_index` | int or None |  | Always empty: a step has no number of its own. |
| <a id="teststep_ended-vector_outer_index"></a>`vector_outer_index` | int or None |  | Number of the enclosing step's vector, when that step is repeated with several values. |

### `test.step_started`

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="description"></a>`description` | str or None |  | Description of the step. |
| <a id="teststep_started-input_units"></a>`input_units` | dict[str, str] | `{}` | Units of the inputs, by name. |
| <a id="teststep_started-inputs"></a>`inputs` | dict[str, Any] | `{}` | Conditions under which the step runs, by name. |
| <a id="teststep_started-retry"></a>`retry` | int | `0` | Attempt of the step: 0 for the first one, 1 for the first retry. |
| <a id="teststep_started-step_index"></a>`step_index` | int | required | Position of the step in the run, counted from 0. |
| <a id="teststep_started-step_name"></a>`step_name` | str | required | Name of the step. |
| <a id="teststep_started-step_path"></a>`step_path` | str |  | Path of the step: the names of the steps around it and its own, joined with `/`. |
| <a id="teststep_started-step_section"></a>`step_section` | str or None |  | Part of the sequence that the step belongs to: `setup`, `main` (the `steps` list) or `cleanup`; empty without a sequence. |
| <a id="teststep_started-step_target"></a>`step_target` | str or None |  | What the step runs: a test function, a sequence or the text of a prompt. |
| <a id="teststep_started-step_type"></a>`step_type` | str or None |  | Kind of step: `test`, `action`, `prompt` or `sequence`. |
| <a id="teststep_started-vector_index"></a>`vector_index` | int or None |  | Always empty: a step has no number of its own. |
| <a id="teststep_started-vector_outer_index"></a>`vector_outer_index` | int or None |  | Number of the enclosing step's vector, when that step is repeated with several values. |

### `test.steps_discovered`

Emitted after instruments connect, before steps execute.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="items"></a>`items` | list[dict[str, JsonValue]] | `[]` | Steps that the run is going to run, in order, with their kind and number of vectors. |

### `test.vector_ended`

Completion of an in-body loop vector (Mode 2).

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="testvector_ended-input_source_methods"></a>`input_source_methods` | dict[str, str] | `{}` | Who or what gave each input, by name: `operator`, `agent_relayed`, `agent`, `auto_answer` or `config`; code wrote those that are not listed. |
| <a id="testvector_ended-input_units"></a>`input_units` | dict[str, str] | `{}` | Units of the inputs, by name. |
| <a id="testvector_ended-inputs"></a>`inputs` | dict[str, Any] | `{}` | Values of the vector, by name. |
| <a id="testvector_ended-message"></a>`message` | str or None |  | Reason for the result, such as the text of an error; empty when there is none. |
| <a id="testvector_ended-outcome"></a>`outcome` | str or None |  | Result of the vector. |
| <a id="testvector_ended-output_pins"></a>`output_pins` | dict[str, str] | `{}` | Pins of the unit where the outputs were read, by name. |
| <a id="testvector_ended-output_source_methods"></a>`output_source_methods` | dict[str, str] | `{}` | Who or what gave each output, by name: `operator`, `agent_relayed`, `agent` or `auto_answer`; code wrote those that are not listed. |
| <a id="testvector_ended-output_units"></a>`output_units` | dict[str, str] | `{}` | Units of the outputs, by name. |
| <a id="testvector_ended-outputs"></a>`outputs` | dict[str, Any] | `{}` | Values that the test recorded without judging them, by name. |
| <a id="testvector_ended-retry"></a>`retry` | int | `0` | Attempt of the vector: 0 for the first one, 1 for the first retry. |
| <a id="testvector_ended-step_index"></a>`step_index` | int | required | Position of the step in the run, counted from 0. |
| <a id="testvector_ended-step_name"></a>`step_name` | str | required | Name of the step. |
| <a id="testvector_ended-step_path"></a>`step_path` | str |  | Path of the step: the names of the steps around it and its own, joined with `/`. |
| <a id="testvector_ended-step_retry"></a>`step_retry` | int | `0` | Attempt of the step: 0 for the first one, 1 for the first retry. |
| <a id="testvector_ended-step_target"></a>`step_target` | str or None |  | What the step runs: a test function, a sequence or the text of a prompt. |
| <a id="testvector_ended-vector_index"></a>`vector_index` | int | `0` | Number of the vector within the step, counted from 0. |
| <a id="testvector_ended-vector_outer_index"></a>`vector_outer_index` | int or None |  | Number of the enclosing step's vector, when that step is repeated with several values. |

### `test.vector_started`

An in-body loop vector is entered (Mode 2: the `vectors` fixture or a `run_vector` loop).

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="testvector_started-input_units"></a>`input_units` | dict[str, str] | `{}` | Units of the inputs, by name. |
| <a id="testvector_started-inputs"></a>`inputs` | dict[str, Any] | `{}` | Values of the vector, by name. |
| <a id="testvector_started-retry"></a>`retry` | int | `0` | Attempt of the vector: 0 for the first one, 1 for the first retry. |
| <a id="testvector_started-step_index"></a>`step_index` | int | required | Position of the step in the run, counted from 0. |
| <a id="testvector_started-step_name"></a>`step_name` | str | required | Name of the step. |
| <a id="testvector_started-step_path"></a>`step_path` | str |  | Path of the step: the names of the steps around it and its own, joined with `/`. |
| <a id="testvector_started-step_retry"></a>`step_retry` | int | `0` | Attempt of the step: 0 for the first one, 1 for the first retry. |
| <a id="testvector_started-step_target"></a>`step_target` | str or None |  | What the step runs: a test function, a sequence or the text of a prompt. |
| <a id="testvector_started-vector_index"></a>`vector_index` | int | `0` | Number of the vector within the step, counted from 0. |
| <a id="testvector_started-vector_outer_index"></a>`vector_outer_index` | int or None |  | Number of the enclosing step's vector, when that step is repeated with several values. |

## Instruments

See [Instruments](../stations/instruments.md).

### `fixture.calibration_warning`

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="days_until_due"></a>`days_until_due` | int or None |  | Days until the calibration expires; negative after it. |
| <a id="definition"></a>`definition` | str or None |  | Instrument definition of the role. |
| <a id="fixturecalibration_warning-message"></a>`message` | str |  | Text of the warning. |
| <a id="role"></a>`role` | str | required | Role of the instrument on the station, such as `dmm`. |
| <a id="serial_number"></a>`serial_number` | str or None |  | Serial number of the instrument. |

### `fixture.identity_verified`

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="actual"></a>`actual` | dict[str, Any] | `{}` | Manufacturer, model and serial number that the instrument reported. |
| <a id="expected"></a>`expected` | dict[str, Any] | `{}` | Manufacturer, model and serial number that were expected. |
| <a id="matches"></a>`matches` | bool | `true` | True when the instrument is the expected one. |
| <a id="mismatches"></a>`mismatches` | list[str] | `[]` | What differs, one text for each difference. |
| <a id="fixtureidentity_verified-role"></a>`role` | str | required | Role of the instrument on the station, such as `dmm`. |

### `fixture.instrument_connected`

Emitted when an instrument is connected and identified.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="cal_certificate"></a>`cal_certificate` | str or None |  | Number or name of the calibration certificate. |
| <a id="cal_due"></a>`cal_due` | str or None |  | Date on which the calibration expires. |
| <a id="cal_lab"></a>`cal_lab` | str or None |  | Laboratory that did the calibration. |
| <a id="cal_last"></a>`cal_last` | str or None |  | Date of the last calibration. |
| <a id="cal_source"></a>`cal_source` | `reported` or `config` or `none` or None |  | Where the calibration date came from: `reported` by the instrument, `config` or `none`. |
| <a id="connected"></a>`connected` | bool | `false` | True after the instrument was connected; false for the entry at the start of the run. |
| <a id="fixtureinstrument_connected-definition"></a>`definition` | str or None |  | Instrument definition of the role. |
| <a id="driver"></a>`driver` | str or None |  | Import path of the driver. |
| <a id="firmware"></a>`firmware` | str or None |  | Firmware version of the instrument. |
| <a id="identity_source"></a>`identity_source` | `reported` or `config` or `none` or None |  | Where the serial number came from: `reported` by the instrument, `config` or `none`. |
| <a id="manufacturer"></a>`manufacturer` | str or None |  | Manufacturer of the instrument. |
| <a id="mocked"></a>`mocked` | bool | `false` | True when a mock was used in place of the instrument. |
| <a id="model"></a>`model` | str or None |  | Model of the instrument. |
| <a id="protocol"></a>`protocol` | str | `visa` | How the instrument is connected, such as `visa` or `serial`. |
| <a id="resource_name"></a>`resource_name` | str | required | Address of the instrument. |
| <a id="fixtureinstrument_connected-role"></a>`role` | str | required | Role of the instrument on the station, such as `dmm`. |
| <a id="fixtureinstrument_connected-serial_number"></a>`serial_number` | str or None |  | Serial number of the instrument. |

### `fixture.instrument_disconnected`

Emitted when an instrument is disconnected during teardown.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="fixtureinstrument_disconnected-definition"></a>`definition` | str or None |  | Instrument definition of the role. |
| <a id="fixtureinstrument_disconnected-role"></a>`role` | str | required | Role of the instrument on the station, such as `dmm`. |
| <a id="fixtureinstrument_disconnected-serial_number"></a>`serial_number` | str or None |  | Serial number of the instrument. |

### `instrument.configure`

Emitted when a driver configure method is called via proxy.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="instrumentconfigure-instrument_role"></a>`instrument_role` | str | required | Role of the instrument on the station, such as `dmm`. |
| <a id="method"></a>`method` | str | required | Method of the driver that was called. |
| <a id="parameters"></a>`parameters` | dict[str, Any] | `{}` | Arguments of the call, by name. |
| <a id="instrumentconfigure-resource_name"></a>`resource_name` | str |  | Address of the instrument. |

### `instrument.released`

Emitted by the pool when an instrument reservation is released.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="instrumentreleased-resource_name"></a>`resource_name` | str | required | Address of the instrument. |
| <a id="instrumentreleased-role"></a>`role` | str | required | Role of the instrument on the station, such as `dmm`. |
| <a id="instrumentreleased-step_index"></a>`step_index` | int or None |  | Position of the step in the run, counted from 0. |
| <a id="instrumentreleased-step_retry"></a>`step_retry` | int or None |  | Attempt of the step: 0 for the first one, 1 for the first retry. |

### `instrument.reserved`

Emitted by the pool when an exclusive instrument reservation is acquired.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="instrumentreserved-resource_name"></a>`resource_name` | str | required | Address of the instrument. |
| <a id="instrumentreserved-role"></a>`role` | str | required | Role of the instrument on the station, such as `dmm`. |
| <a id="instrumentreserved-step_index"></a>`step_index` | int or None |  | Position of the step in the run, counted from 0. |
| <a id="instrumentreserved-step_retry"></a>`step_retry` | int or None |  | Attempt of the step: 0 for the first one, 1 for the first retry. |
| <a id="waited_ms"></a>`waited_ms` | float | required | Milliseconds that the step waited until the instrument was free. |

### `instrument.set`

Emitted when a driver set method is called via proxy.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="attribute"></a>`attribute` | str | required | Setting that was changed. |
| <a id="channel_id"></a>`channel_id` | str | required | Channel name under which the setting is recorded. |
| <a id="instrumentset-instrument_role"></a>`instrument_role` | str | required | Role of the instrument on the station, such as `dmm`. |
| <a id="instrumentset-resource_name"></a>`resource_name` | str |  | Address of the instrument. |
| <a id="instrumentset-unit"></a>`unit` | str or None |  | Unit of the value. |
| <a id="instrumentset-value"></a>`value` | Any |  | New value. |

### `route.closed`

Emitted when switch channels are closed to activate a route.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="channels"></a>`channels` | list[str] | required | Channels of the switch that were closed. |
| <a id="connection_name"></a>`connection_name` | str | required | Connection of the fixture that the channels belong to. |
| <a id="switch_role"></a>`switch_role` | str | required | Role of the switch on the station. |

### `route.opened`

Emitted when switch channels are opened to deactivate a route.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="routeopened-channels"></a>`channels` | list[str] | required | Channels of the switch that were opened. |
| <a id="routeopened-connection_name"></a>`connection_name` | str | required | Connection of the fixture that the channels belong to. |
| <a id="routeopened-switch_role"></a>`switch_role` | str | required | Role of the switch on the station. |

## Channels and files

See [Channels](../data/channels.md).

### `channel.checkpoint`

Low-rate liveness + progress marker from an active channel producer.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="sample_offset"></a>`sample_offset` | int | `0` | Number of samples that are saved so far. |
| <a id="uri"></a>`uri` | str | required | Address of the recording. |

### `channel.ended`

A channel was sealed for this session.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="channelended-channel_id"></a>`channel_id` | str | required | Name of the channel. |
| <a id="channelended-reason"></a>`reason` | str | required | Why the recording ended. |
| <a id="site"></a>`site` | str or None |  | Site that recorded the channel, by name or number; empty with one site. |

### `channel.started`

A stream received its first sample in this session.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="channelstarted-channel_id"></a>`channel_id` | str | required | Name of the channel. |
| <a id="channelstarted-instrument_channel"></a>`instrument_channel` | str or None |  | Channel of the instrument. |
| <a id="instrument_resource_name"></a>`instrument_resource_name` | str or None |  | Address of the instrument. |
| <a id="channelstarted-instrument_role"></a>`instrument_role` | str or None |  | Role of the instrument that the samples come from; empty when a script wrote them. |
| <a id="channelstarted-site"></a>`site` | str or None |  | Site that recorded the channel, by name or number; empty with one site. |
| <a id="channelstarted-source_method"></a>`source_method` | str or None |  | Method of the driver that read the samples. |
| <a id="channelstarted-unit"></a>`unit` | str or None |  | Unit of the samples. |
| <a id="channelstarted-uut_pin"></a>`uut_pin` | str or None |  | Pin of the unit where the samples were read. |

### `file.checkpoint`

Low-rate liveness + progress marker from an active file sink.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="byte_offset"></a>`byte_offset` | int | `0` | Number of bytes that are saved so far. |
| <a id="filecheckpoint-uri"></a>`uri` | str | required | Address of the file. |

### `file.ended`

Emitted when a FileStore streaming sink closes.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="file_id"></a>`file_id` | UUID | required | Id of the file. |
| <a id="size_bytes"></a>`size_bytes` | int or None |  | Size of the file in bytes. |
| <a id="fileended-uri"></a>`uri` | str or None |  | Address of the file. |

### `file.started`

Emitted when a FileStore streaming sink opens.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="filestarted-file_id"></a>`file_id` | UUID | required | Id of the file. |
| <a id="format"></a>`format` | str |  | Format of the file, such as `png`. |
| <a id="filestarted-name"></a>`name` | str |  | Name of the file. |

## Prompts

See [Prompts](../tests/prompts.md).

### `prompt.answer_offered`

Emitted by any process that answers an open prompt.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="answer"></a>`answer` | object | required | Answer that was given. |
| <a id="answered_by"></a>`answered_by` | `operator` or `agent` or `agent_relayed` | `operator` | Who chose the answer: `operator`; `agent_relayed`, a person's answer that an AI agent passed on; or `agent`, an AI agent's own answer. |
| <a id="prompt_id"></a>`prompt_id` | UUID | required | Id of the prompt. |

### `prompt.answered`

Emitted when an operator prompt receives a response.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="choice"></a>`choice` | int or None |  | Position of the chosen answer in `choices`, counted from 0. |
| <a id="duration_seconds"></a>`duration_seconds` | float | required | Seconds that the prompt was open. |
| <a id="promptanswered-prompt_id"></a>`prompt_id` | UUID | required | Id of the prompt. |
| <a id="prompt_type"></a>`prompt_type` | str or None | required | Kind of prompt: `confirm`, `choice`, `text` or `number`; empty where an event saved by an earlier release does not say whether it asked for text or a number. |
| <a id="response_type"></a>`response_type` | str | required | How the prompt ended: `answered`, `auto_answered`, `agent_answered`, `stopped` or `timed_out`. |
| <a id="promptanswered-value"></a>`value` | str or None |  | Text or number that was entered. |

### `prompt.opened`

Emitted when an operator prompt is shown, pausing test execution.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="agent_answers_allowed"></a>`agent_answers_allowed` | bool or None |  | True when an AI agent may give an answer of its own. |
| <a id="blocking"></a>`blocking` | bool | `true` | True when the run waits for the answer. |
| <a id="choices"></a>`choices` | list[str] or None |  | Answers to choose from, in order. |
| <a id="input_type"></a>`input_type` | str or None |  | What is entered: `text` or `number`. |
| <a id="promptopened-message"></a>`message` | str | required | Text that the operator reads. |
| <a id="promptopened-prompt_id"></a>`prompt_id` | UUID | required | Id of the prompt. |
| <a id="promptopened-prompt_type"></a>`prompt_type` | str or None | required | Kind of prompt: `confirm`, `choice`, `text` or `number`; empty where an event saved by an earlier release does not say whether it asked for text or a number. |
| <a id="promptopened-step_name"></a>`step_name` | str or None |  | Name of the step that asks. |
| <a id="suggestions"></a>`suggestions` | list[str] or None |  | Values that were entered for this prompt before, newest first. |
| <a id="title"></a>`title` | str | required | Title of the prompt. |

## Event file

See [Events](../data/events.md).

An event file is an Arrow IPC stream named `{session_id}-{pid}.arrow`, with `_0001` and up on later parts; `json` holds the whole event.

| Column | Type |
|---|---|
| <a id="event-file-channel_id"></a>`channel_id` | string |
| <a id="event-file-definition"></a>`definition` | string |
| <a id="event_offset"></a>`event_offset` | int64 |
| <a id="event_type"></a>`event_type` | string |
| <a id="event-file-file_id"></a>`file_id` | string |
| <a id="event-file-fixture_definition"></a>`fixture_definition` | string |
| <a id="event-file-format"></a>`format` | string |
| <a id="event-file-id"></a>`id` | string |
| <a id="event-file-instrument_role"></a>`instrument_role` | string |
| <a id="json"></a>`json` | string |
| <a id="event-file-measurement_name"></a>`measurement_name` | string |
| <a id="event-file-name"></a>`name` | string |
| <a id="event-file-occurred_at"></a>`occurred_at` | timestamp[us, tz=UTC] |
| <a id="event-file-operator_id"></a>`operator_id` | string |
| <a id="event-file-outcome"></a>`outcome` | string |
| <a id="event-file-prompt_id"></a>`prompt_id` | string |
| <a id="event-file-prompt_type"></a>`prompt_type` | string |
| <a id="event-file-reason"></a>`reason` | string |
| <a id="event-file-received_at"></a>`received_at` | timestamp[us, tz=UTC] |
| <a id="event-file-resource_name"></a>`resource_name` | string |
| <a id="event-file-response_type"></a>`response_type` | string |
| <a id="event-file-role"></a>`role` | string |
| <a id="event-file-run_id"></a>`run_id` | string |
| <a id="event-file-session_id"></a>`session_id` | string |
| <a id="event-file-station_definition"></a>`station_definition` | string |
| <a id="event-file-station_hostname"></a>`station_hostname` | string |
| <a id="event-file-step_name"></a>`step_name` | string |
| <a id="event-file-step_path"></a>`step_path` | string |
| <a id="event-file-step_target"></a>`step_target` | string |
| <a id="event-file-uut_serial_number"></a>`uut_serial_number` | string |
| <a id="writer_key"></a>`writer_key` | string |
<!-- GENERATED:events:end -->
