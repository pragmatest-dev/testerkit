# Events

Every event type, what it carries, and the columns of an event file.

<!-- GENERATED:events:start -->
## Common fields

See [Events](../data/events.md).

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="derived"></a>`derived` | bool | `false` |  |
| <a id="id"></a>`id` | UUID | set by TesterKit |  |
| <a id="occurred_at"></a>`occurred_at` | datetime | set by TesterKit |  |
| <a id="received_at"></a>`received_at` | datetime or None |  |  |
| <a id="replicated"></a>`replicated` | bool | `false` |  |
| <a id="run_id"></a>`run_id` | UUID or None |  |  |
| <a id="session_id"></a>`session_id` | UUID | set by TesterKit |  |

## Session and run

See [Sessions](../data/sessions.md).

### `diagnostic.error`

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="details"></a>`details` | dict[str, Any] | `{}` |  |
| <a id="message"></a>`message` | str |  |  |
| <a id="source"></a>`source` | str |  |  |

### `diagnostic.warning`

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="diagnosticwarning-details"></a>`details` | dict[str, Any] | `{}` |  |
| <a id="diagnosticwarning-message"></a>`message` | str |  |  |
| <a id="diagnosticwarning-source"></a>`source` | str |  |  |

### `fixture.uut_scanned`

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="scan_source"></a>`scan_source` | str or None |  |  |
| <a id="uut_serial_number"></a>`uut_serial_number` | str | required |  |

### `run.ended`

Emitted at the end of a test run.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="input_source_methods"></a>`input_source_methods` | dict[str, str] | `{}` |  |
| <a id="input_units"></a>`input_units` | dict[str, str] | `{}` |  |
| <a id="inputs"></a>`inputs` | dict[str, Any] | `{}` |  |
| <a id="runended-message"></a>`message` | str or None |  |  |
| <a id="outcome"></a>`outcome` | str or None |  |  |
| <a id="output_pins"></a>`output_pins` | dict[str, str] | `{}` |  |
| <a id="output_source_methods"></a>`output_source_methods` | dict[str, str] | `{}` |  |
| <a id="output_units"></a>`output_units` | dict[str, str] | `{}` |  |
| <a id="outputs"></a>`outputs` | dict[str, Any] | `{}` |  |

### `run.materialized`

Emitted by a materializer after a run's state has been written to a durable, query-optimized backend.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="destination"></a>`destination` | str | required |  |
| <a id="materialized_at"></a>`materialized_at` | datetime | set by TesterKit |  |
| <a id="materializer"></a>`materializer` | str | required |  |
| <a id="row_counts"></a>`row_counts` | dict[str, int] or None |  |  |

### `run.started`

Emitted once per test run.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="client"></a>`client` | str | set by TesterKit |  |
| <a id="config_hash"></a>`config_hash` | str or None |  |  |
| <a id="environment_json"></a>`environment_json` | str or None |  |  |
| <a id="fixture_definition"></a>`fixture_definition` | str or None |  |  |
| <a id="fixture_manufacturer"></a>`fixture_manufacturer` | str or None |  |  |
| <a id="fixture_model"></a>`fixture_model` | str or None |  |  |
| <a id="fixture_serial_number"></a>`fixture_serial_number` | str or None |  |  |
| <a id="git_branch"></a>`git_branch` | str or None |  |  |
| <a id="git_commit"></a>`git_commit` | str or None |  |  |
| <a id="git_remote"></a>`git_remote` | str or None |  |  |
| <a id="machine_id"></a>`machine_id` | str or None |  |  |
| <a id="operator_id"></a>`operator_id` | str or None |  |  |
| <a id="operator_name"></a>`operator_name` | str or None |  |  |
| <a id="part_definition"></a>`part_definition` | str or None |  |  |
| <a id="part_name"></a>`part_name` | str or None |  |  |
| <a id="part_revision"></a>`part_revision` | str or None |  |  |
| <a id="pid"></a>`pid` | int or None |  |  |
| <a id="profile_id"></a>`profile_id` | str or None |  |  |
| <a id="project_name"></a>`project_name` | str or None |  |  |
| <a id="sequence_id"></a>`sequence_id` | str or None |  |  |
| <a id="site_index"></a>`site_index` | int | `0` |  |
| <a id="site_name"></a>`site_name` | str or None |  |  |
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
| <a id="uut_identity_source"></a>`uut_identity_source` | str or None |  |  |
| <a id="uut_lot_number"></a>`uut_lot_number` | str or None |  |  |
| <a id="uut_part_number"></a>`uut_part_number` | str or None |  |  |
| <a id="uut_revision"></a>`uut_revision` | str or None |  |  |
| <a id="runstarted-uut_serial_number"></a>`uut_serial_number` | str |  |  |

### `session.ended`

Emitted at the end of a session.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="reason"></a>`reason` | str or None |  |  |

### `session.started`

Emitted once at the start of a session (interactive or test orchestrator).

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="abandon_grace_seconds"></a>`abandon_grace_seconds` | float or None |  |  |
| <a id="abandon_reason"></a>`abandon_reason` | str or None |  |  |
| <a id="sessionstarted-client"></a>`client` | str | set by TesterKit |  |
| <a id="sessionstarted-fixture_definition"></a>`fixture_definition` | str or None |  |  |
| <a id="idle_lease_seconds"></a>`idle_lease_seconds` | float or None |  |  |
| <a id="sessionstarted-machine_id"></a>`machine_id` | str or None |  |  |
| <a id="sessionstarted-operator_id"></a>`operator_id` | str or None |  |  |
| <a id="sessionstarted-operator_name"></a>`operator_name` | str or None |  |  |
| <a id="sessionstarted-pid"></a>`pid` | int or None |  |  |
| <a id="process_uuid"></a>`process_uuid` | str or None |  |  |
| <a id="session_type"></a>`session_type` | str | `test_run` |  |
| <a id="site_count"></a>`site_count` | int | `1` |  |
| <a id="site_names"></a>`site_names` | list[str or None] | `[]` |  |
| <a id="sessionstarted-station_definition"></a>`station_definition` | str or None |  |  |
| <a id="sessionstarted-station_hostname"></a>`station_hostname` | str or None |  |  |
| <a id="sessionstarted-station_location"></a>`station_location` | str or None |  |  |
| <a id="sessionstarted-station_name"></a>`station_name` | str or None |  |  |

### `site.completed`

Emitted when a UUT site finishes execution.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="error_message"></a>`error_message` | str or None |  |  |
| <a id="sitecompleted-outcome"></a>`outcome` | str | required |  |
| <a id="sitecompleted-site_index"></a>`site_index` | int | required |  |
| <a id="sitecompleted-site_name"></a>`site_name` | str or None |  |  |

### `site.started`

Emitted when a UUT site begins execution.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="sitestarted-site_index"></a>`site_index` | int | required |  |
| <a id="sitestarted-site_name"></a>`site_name` | str or None |  |  |
| <a id="sitestarted-uut_serial_number"></a>`uut_serial_number` | str | required |  |

### `sync.arrived`

Nothing emits this any more; it exists only to read older event logs.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="name"></a>`name` | str | required |  |
| <a id="syncarrived-site_index"></a>`site_index` | int | required |  |

### `sync.release`

Nothing emits this any more; it exists only to read older event logs.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="syncrelease-name"></a>`name` | str | required |  |

## Steps and measurements

See [Step records](../data/step-records.md).

### `test.measurement`

A single measurement.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="characteristic"></a>`characteristic` | str or None |  |  |
| <a id="fixture_connection"></a>`fixture_connection` | str or None |  |  |
| <a id="testmeasurement-inputs"></a>`inputs` | dict[str, Any] | `{}` |  |
| <a id="instrument_channel"></a>`instrument_channel` | str or None |  |  |
| <a id="instrument_role"></a>`instrument_role` | str or None |  |  |
| <a id="limit_comparator"></a>`limit_comparator` | str or None |  |  |
| <a id="limit_high"></a>`limit_high` | float or None |  |  |
| <a id="limit_low"></a>`limit_low` | float or None |  |  |
| <a id="limit_nominal"></a>`limit_nominal` | float or None |  |  |
| <a id="measurement_name"></a>`measurement_name` | str | required |  |
| <a id="measurement_timestamp"></a>`measurement_timestamp` | datetime or None |  |  |
| <a id="testmeasurement-outcome"></a>`outcome` | str or None |  |  |
| <a id="testmeasurement-outputs"></a>`outputs` | dict[str, Any] | `{}` |  |
| <a id="retry"></a>`retry` | int | `0` |  |
| <a id="spec_ref"></a>`spec_ref` | str or None |  |  |
| <a id="step_index"></a>`step_index` | int | required |  |
| <a id="step_name"></a>`step_name` | str | required |  |
| <a id="step_path"></a>`step_path` | str |  |  |
| <a id="step_retry"></a>`step_retry` | int | `0` |  |
| <a id="unit"></a>`unit` | str or None |  |  |
| <a id="uut_pin"></a>`uut_pin` | str or None |  |  |
| <a id="value"></a>`value` | float or None |  |  |
| <a id="vector_index"></a>`vector_index` | int or None |  |  |
| <a id="vector_outer_index"></a>`vector_outer_index` | int or None |  |  |

### `test.observation`

Emitted by `Context.observe(key, value)`.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="level"></a>`level` | `run` or None |  |  |
| <a id="testobservation-name"></a>`name` | str | required |  |
| <a id="testobservation-retry"></a>`retry` | int | `0` |  |
| <a id="source_method"></a>`source_method` | str or None |  |  |
| <a id="testobservation-step_index"></a>`step_index` | int | `0` |  |
| <a id="testobservation-step_name"></a>`step_name` | str |  |  |
| <a id="testobservation-step_path"></a>`step_path` | str |  |  |
| <a id="testobservation-unit"></a>`unit` | str or None |  |  |
| <a id="testobservation-uut_pin"></a>`uut_pin` | str or None |  |  |
| <a id="testobservation-value"></a>`value` | Any |  |  |
| <a id="testobservation-vector_index"></a>`vector_index` | int or None |  |  |

### `test.step_ended`

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="teststep_ended-input_source_methods"></a>`input_source_methods` | dict[str, str] | `{}` |  |
| <a id="teststep_ended-input_units"></a>`input_units` | dict[str, str] | `{}` |  |
| <a id="teststep_ended-inputs"></a>`inputs` | dict[str, Any] | `{}` |  |
| <a id="teststep_ended-message"></a>`message` | str or None |  |  |
| <a id="teststep_ended-outcome"></a>`outcome` | str or None |  |  |
| <a id="teststep_ended-output_pins"></a>`output_pins` | dict[str, str] | `{}` |  |
| <a id="teststep_ended-output_source_methods"></a>`output_source_methods` | dict[str, str] | `{}` |  |
| <a id="teststep_ended-output_units"></a>`output_units` | dict[str, str] | `{}` |  |
| <a id="teststep_ended-outputs"></a>`outputs` | dict[str, Any] | `{}` |  |
| <a id="teststep_ended-retry"></a>`retry` | int | `0` |  |
| <a id="teststep_ended-step_index"></a>`step_index` | int | required |  |
| <a id="teststep_ended-step_name"></a>`step_name` | str | required |  |
| <a id="teststep_ended-step_path"></a>`step_path` | str |  |  |
| <a id="step_section"></a>`step_section` | str or None |  |  |
| <a id="step_target"></a>`step_target` | str or None |  |  |
| <a id="step_type"></a>`step_type` | str or None |  |  |
| <a id="teststep_ended-vector_index"></a>`vector_index` | int or None |  |  |
| <a id="teststep_ended-vector_outer_index"></a>`vector_outer_index` | int or None |  |  |

### `test.step_started`

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="description"></a>`description` | str or None |  |  |
| <a id="teststep_started-input_units"></a>`input_units` | dict[str, str] | `{}` |  |
| <a id="teststep_started-inputs"></a>`inputs` | dict[str, Any] | `{}` |  |
| <a id="teststep_started-retry"></a>`retry` | int | `0` |  |
| <a id="teststep_started-step_index"></a>`step_index` | int | required |  |
| <a id="teststep_started-step_name"></a>`step_name` | str | required |  |
| <a id="teststep_started-step_path"></a>`step_path` | str |  |  |
| <a id="teststep_started-step_section"></a>`step_section` | str or None |  |  |
| <a id="teststep_started-step_target"></a>`step_target` | str or None |  |  |
| <a id="teststep_started-step_type"></a>`step_type` | str or None |  |  |
| <a id="teststep_started-vector_index"></a>`vector_index` | int or None |  |  |
| <a id="teststep_started-vector_outer_index"></a>`vector_outer_index` | int or None |  |  |

### `test.steps_discovered`

Emitted after instruments connect, before steps execute.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="items"></a>`items` | list[dict[str, JsonValue]] | `[]` |  |

### `test.vector_ended`

Completion of an in-body loop vector (Mode 2).

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="testvector_ended-input_source_methods"></a>`input_source_methods` | dict[str, str] | `{}` |  |
| <a id="testvector_ended-input_units"></a>`input_units` | dict[str, str] | `{}` |  |
| <a id="testvector_ended-inputs"></a>`inputs` | dict[str, Any] | `{}` |  |
| <a id="testvector_ended-message"></a>`message` | str or None |  |  |
| <a id="testvector_ended-outcome"></a>`outcome` | str or None |  |  |
| <a id="testvector_ended-output_pins"></a>`output_pins` | dict[str, str] | `{}` |  |
| <a id="testvector_ended-output_source_methods"></a>`output_source_methods` | dict[str, str] | `{}` |  |
| <a id="testvector_ended-output_units"></a>`output_units` | dict[str, str] | `{}` |  |
| <a id="testvector_ended-outputs"></a>`outputs` | dict[str, Any] | `{}` |  |
| <a id="testvector_ended-retry"></a>`retry` | int | `0` |  |
| <a id="testvector_ended-step_index"></a>`step_index` | int | required |  |
| <a id="testvector_ended-step_name"></a>`step_name` | str | required |  |
| <a id="testvector_ended-step_path"></a>`step_path` | str |  |  |
| <a id="testvector_ended-step_retry"></a>`step_retry` | int | `0` |  |
| <a id="testvector_ended-step_target"></a>`step_target` | str or None |  |  |
| <a id="testvector_ended-vector_index"></a>`vector_index` | int | `0` |  |
| <a id="testvector_ended-vector_outer_index"></a>`vector_outer_index` | int or None |  |  |

### `test.vector_started`

An in-body loop vector is entered (Mode 2: the `vectors` fixture or a `run_vector` loop).

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="testvector_started-input_units"></a>`input_units` | dict[str, str] | `{}` |  |
| <a id="testvector_started-inputs"></a>`inputs` | dict[str, Any] | `{}` |  |
| <a id="testvector_started-retry"></a>`retry` | int | `0` |  |
| <a id="testvector_started-step_index"></a>`step_index` | int | required |  |
| <a id="testvector_started-step_name"></a>`step_name` | str | required |  |
| <a id="testvector_started-step_path"></a>`step_path` | str |  |  |
| <a id="testvector_started-step_retry"></a>`step_retry` | int | `0` |  |
| <a id="testvector_started-step_target"></a>`step_target` | str or None |  |  |
| <a id="testvector_started-vector_index"></a>`vector_index` | int | `0` |  |
| <a id="testvector_started-vector_outer_index"></a>`vector_outer_index` | int or None |  |  |

## Instruments

See [Instruments](../stations/instruments.md).

### `fixture.calibration_warning`

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="days_until_due"></a>`days_until_due` | int or None |  |  |
| <a id="definition"></a>`definition` | str or None |  |  |
| <a id="fixturecalibration_warning-message"></a>`message` | str |  |  |
| <a id="role"></a>`role` | str | required |  |
| <a id="serial_number"></a>`serial_number` | str or None |  |  |

### `fixture.identity_verified`

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="actual"></a>`actual` | dict[str, Any] | `{}` |  |
| <a id="expected"></a>`expected` | dict[str, Any] | `{}` |  |
| <a id="matches"></a>`matches` | bool | `true` |  |
| <a id="mismatches"></a>`mismatches` | list[str] | `[]` |  |
| <a id="fixtureidentity_verified-role"></a>`role` | str | required |  |

### `fixture.instrument_connected`

Emitted when an instrument is connected and identified.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="cal_certificate"></a>`cal_certificate` | str or None |  |  |
| <a id="cal_due"></a>`cal_due` | str or None |  |  |
| <a id="cal_lab"></a>`cal_lab` | str or None |  |  |
| <a id="cal_last"></a>`cal_last` | str or None |  |  |
| <a id="cal_source"></a>`cal_source` | `reported` or `config` or `none` or None |  |  |
| <a id="connected"></a>`connected` | bool | `false` |  |
| <a id="fixtureinstrument_connected-definition"></a>`definition` | str or None |  |  |
| <a id="driver"></a>`driver` | str or None |  |  |
| <a id="firmware"></a>`firmware` | str or None |  |  |
| <a id="identity_source"></a>`identity_source` | `reported` or `config` or `none` or None |  |  |
| <a id="manufacturer"></a>`manufacturer` | str or None |  |  |
| <a id="mocked"></a>`mocked` | bool | `false` |  |
| <a id="model"></a>`model` | str or None |  |  |
| <a id="protocol"></a>`protocol` | str | `visa` |  |
| <a id="resource_name"></a>`resource_name` | str | required |  |
| <a id="fixtureinstrument_connected-role"></a>`role` | str | required |  |
| <a id="fixtureinstrument_connected-serial_number"></a>`serial_number` | str or None |  |  |

### `fixture.instrument_disconnected`

Emitted when an instrument is disconnected during teardown.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="fixtureinstrument_disconnected-definition"></a>`definition` | str or None |  |  |
| <a id="fixtureinstrument_disconnected-role"></a>`role` | str | required |  |
| <a id="fixtureinstrument_disconnected-serial_number"></a>`serial_number` | str or None |  |  |

### `instrument.configure`

Emitted when a driver configure method is called via proxy.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="instrumentconfigure-instrument_role"></a>`instrument_role` | str | required |  |
| <a id="method"></a>`method` | str | required |  |
| <a id="parameters"></a>`parameters` | dict[str, Any] | `{}` |  |
| <a id="instrumentconfigure-resource_name"></a>`resource_name` | str |  |  |

### `instrument.released`

Emitted by the pool when an instrument reservation is released.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="instrumentreleased-resource_name"></a>`resource_name` | str | required |  |
| <a id="instrumentreleased-role"></a>`role` | str | required |  |
| <a id="instrumentreleased-step_index"></a>`step_index` | int or None |  |  |
| <a id="instrumentreleased-step_retry"></a>`step_retry` | int or None |  |  |

### `instrument.reserved`

Emitted by the pool when an exclusive instrument reservation is acquired.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="instrumentreserved-resource_name"></a>`resource_name` | str | required |  |
| <a id="instrumentreserved-role"></a>`role` | str | required |  |
| <a id="instrumentreserved-step_index"></a>`step_index` | int or None |  |  |
| <a id="instrumentreserved-step_retry"></a>`step_retry` | int or None |  |  |
| <a id="waited_ms"></a>`waited_ms` | float | required |  |

### `instrument.set`

Emitted when a driver set method is called via proxy.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="attribute"></a>`attribute` | str | required |  |
| <a id="channel_id"></a>`channel_id` | str | required |  |
| <a id="instrumentset-instrument_role"></a>`instrument_role` | str | required |  |
| <a id="instrumentset-resource_name"></a>`resource_name` | str |  |  |
| <a id="instrumentset-unit"></a>`unit` | str or None |  |  |
| <a id="instrumentset-value"></a>`value` | Any |  |  |

### `route.closed`

Emitted when switch channels are closed to activate a route.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="channels"></a>`channels` | list[str] | required |  |
| <a id="connection_name"></a>`connection_name` | str | required |  |
| <a id="switch_role"></a>`switch_role` | str | required |  |

### `route.opened`

Emitted when switch channels are opened to deactivate a route.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="routeopened-channels"></a>`channels` | list[str] | required |  |
| <a id="routeopened-connection_name"></a>`connection_name` | str | required |  |
| <a id="routeopened-switch_role"></a>`switch_role` | str | required |  |

## Channels and files

See [Channels](../data/channels.md).

### `channel.checkpoint`

Low-rate liveness + progress marker from an active channel producer.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="sample_offset"></a>`sample_offset` | int | `0` |  |
| <a id="uri"></a>`uri` | str | required |  |

### `channel.ended`

A channel was sealed for this session.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="channelended-channel_id"></a>`channel_id` | str | required |  |
| <a id="channelended-reason"></a>`reason` | str | required |  |
| <a id="site"></a>`site` | str or None |  |  |

### `channel.started`

A stream received its first sample in this session.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="channelstarted-channel_id"></a>`channel_id` | str | required |  |
| <a id="channelstarted-instrument_channel"></a>`instrument_channel` | str or None |  |  |
| <a id="instrument_resource_name"></a>`instrument_resource_name` | str or None |  |  |
| <a id="channelstarted-instrument_role"></a>`instrument_role` | str or None |  |  |
| <a id="channelstarted-site"></a>`site` | str or None |  |  |
| <a id="channelstarted-source_method"></a>`source_method` | str or None |  |  |
| <a id="channelstarted-unit"></a>`unit` | str or None |  |  |
| <a id="channelstarted-uut_pin"></a>`uut_pin` | str or None |  |  |

### `file.checkpoint`

Low-rate liveness + progress marker from an active file sink.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="byte_offset"></a>`byte_offset` | int | `0` |  |
| <a id="filecheckpoint-uri"></a>`uri` | str | required |  |

### `file.ended`

Emitted when a FileStore streaming sink closes.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="file_id"></a>`file_id` | UUID | required |  |
| <a id="size_bytes"></a>`size_bytes` | int or None |  |  |
| <a id="fileended-uri"></a>`uri` | str or None |  |  |

### `file.started`

Emitted when a FileStore streaming sink opens.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="filestarted-file_id"></a>`file_id` | UUID | required |  |
| <a id="format"></a>`format` | str |  |  |
| <a id="filestarted-name"></a>`name` | str |  |  |

## Prompts

See [Prompts](../tests/prompts.md).

### `dialog.answer_offered`

Emitted by any process that answers an open dialog.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="answer"></a>`answer` | object | required |  |
| <a id="answered_by"></a>`answered_by` | `operator` or `agent` | `operator` |  |
| <a id="dialog_id"></a>`dialog_id` | UUID | required |  |

### `dialog.opened`

Emitted when an operator dialog is shown, pausing test execution.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="agent_answers_allowed"></a>`agent_answers_allowed` | bool or None |  |  |
| <a id="blocking"></a>`blocking` | bool | `true` |  |
| <a id="choices"></a>`choices` | list[str] or None |  |  |
| <a id="dialogopened-dialog_id"></a>`dialog_id` | UUID | required |  |
| <a id="dialog_type"></a>`dialog_type` | str | required |  |
| <a id="input_type"></a>`input_type` | str or None |  |  |
| <a id="dialogopened-message"></a>`message` | str | required |  |
| <a id="dialogopened-step_name"></a>`step_name` | str or None |  |  |
| <a id="suggestions"></a>`suggestions` | list[str] or None |  |  |
| <a id="title"></a>`title` | str | required |  |

### `dialog.responded`

Emitted when an operator dialog receives a response.

| Field | Type | Default | Meaning |
|---|---|---|---|
| <a id="choice"></a>`choice` | int or None |  |  |
| <a id="dialogresponded-dialog_id"></a>`dialog_id` | UUID | required |  |
| <a id="dialogresponded-dialog_type"></a>`dialog_type` | str | required |  |
| <a id="duration_seconds"></a>`duration_seconds` | float | required |  |
| <a id="response_type"></a>`response_type` | str | required |  |
| <a id="dialogresponded-value"></a>`value` | str or None |  |  |

## Event file

See [Events](../data/events.md).

An event file is an Arrow IPC stream named `{session_id}-{pid}.arrow`, with `_0001` and up on later parts; `json` holds the whole event.

| Column | Type |
|---|---|
| <a id="event-file-channel_id"></a>`channel_id` | string |
| <a id="event-file-definition"></a>`definition` | string |
| <a id="event-file-dialog_id"></a>`dialog_id` | string |
| <a id="event-file-dialog_type"></a>`dialog_type` | string |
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
