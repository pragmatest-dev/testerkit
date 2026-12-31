# Events

An event is one entry in TesterKit's record of what happened, with the time it happened. The start of a step, a measurement and the connection of an instrument are events.

A saved run holds the results. The events also hold the order in which things happened, including what happened outside a run, such as connecting the instruments before the first test. You don't write events yourself.

## Event

The [`08-waveform-evidence` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/08-waveform-evidence) has one test. It captures a waveform from a [mock](../stations/mocks.md) oscilloscope, an object that takes the place of its driver and returns preset values, and checks two values calculated from it. These are the events of one run, in order:

| Time | Event type | What happened |
|---|---|---|
| 03:28:32 | `session.started` | `pytest` started |
| 03:28:39 | `run.started` | the run of unit SN001 began |
| 03:28:39 | `steps.discovered` | the steps to run were listed |
| 03:28:39 | `step.started` | `test_psu_step_response` began |
| 03:28:41 | `channel.started` | the first data arrived in the channel `scope_step` |
| 03:28:41 | `output.recorded` | the waveform was linked to the step |
| 03:28:41 | `measurement.recorded` | `rise_time_us` = 11.0, passed |
| 03:28:41 | `measurement.recorded` | `overshoot_v` = 0.0388, passed |
| 03:28:41 | `step.ended` | the step passed |
| 03:28:41 | `run.ended` | the run passed |
| 03:28:41 | `channel.ended` | the channel closed |
| 03:28:41 | `session.ended` | `pytest` finished |
| 03:28:42 | `run.materialized` | the run file was saved |

Every event has a type, the time it happened in UTC, and the ID of its [session](sessions.md). The rest depends on the type: a `measurement.recorded` has the name, value, unit, limits and outcome.

## Event groups

The first part of the type is its group:

| Group | What it records |
|---|---|
| `session` | the start and end of a session |
| `run` | the start, the end and the saving of a run |
| `steps`, `step` | the list of steps to run, and the start and end of each step |
| `vector` | the start and end of a [vector](data-model.md#vector) in a loop |
| `measurement` | a measurement |
| `output` | a value saved with `observe` |
| `instrument` | connecting, identifying and disconnecting an instrument, a setting changed, a call that configures, a [reservation](../stations/reservation.md) taken or released |
| `route` | a [switch route](../fixtures/routes.md) closed or opened |
| `channel` | the start and end of a [channel](channels.md) |
| `file` | the start and end of a file written during the test |
| `prompt` | a [question to the operator](../tests/prompts.md) and its answer |
| `site` | the start and end of each [site](../fixtures/sites.md) when units are tested at the same time |
| `warning` | a [warning of TesterKit](#warnings) during a run |

[Events](../reference/event-types.md) in the reference lists every type with its fields.

The samples of a channel are not events. `channel.started` is recorded once for each signal in a session, however many samples follow.

## Warnings

Each warning that TesterKit gives in a `pytest` run, such as an instrument past its calibration date or a limit that no measurement used, is saved as a `warning.raised` event. It has the text in `message` and the step in `step_path` and `step_index`.

- A warning of a test belongs to the test's step, also when it comes from the setup or teardown of a fixture. A fixture that serves a whole class or file warns in the step of the first test for its setup, and of the last for its teardown.
- A warning has no step when its test got no step record, or when it comes from outside the tests, such as while files are read or when the instruments are disconnected after the last test.
- The same text is saved once for a step, whatever the number of its vectors or attempts.
- A warning that `filterwarnings` or `-W` filters out is neither shown nor saved. The same holds for one that a test takes itself with `pytest.warns`.
- Warnings of other libraries, and those your code raises itself, are not saved.
- A warning from before the run began, such as one about a file that was read, is saved when the run starts. With several sites, each site's run also has the warnings the starting process gave before it started the sites; one it gives later, or one too long to hand to the sites, is saved once in the session, without a run, and shows on the [Events screen](../operator-ui/events.md) and in `testerkit events`.
- A warning changes no outcome.

The [run page](../operator-ui/run-page.md) and the [Live run](../operator-ui/live.md) screen show the number of warnings. `testerkit show`, the [reports](../analysis/reports.md), the HTTP API and the agent tool `testerkit_runs` list their texts with their steps.

## Events and runs

While a run is going on, its state in the operator UI comes from its events. When `run.ended` arrives, TesterKit collects the run's events, writes the [run file](../reference/run-file.md) and records `run.materialized`. If the file can't be written, the run is listed as [not saved](refused-runs.md) and is tried again from its events.

The events are saved during the test, so a run whose process was killed can still get a file: see [Crash behavior](data-stores.md#crash-behavior).

Events of a run carry its run ID. Some have only the session ID: the start and end of the session, connecting an instrument before the run began, setting an instrument that the session opened, and the start and end of its channels. To see everything around a run, list the events of its session.

## Event uses

- **Follow the order of a failure.** The settings of an instrument, its reservations and the measurements stand in one list with their times.
- **See what happened without a run.** A script that [connects to the station](../runs/bench-sessions.md) leaves events too.

For results, such as the yield of a part or the history of a measurement, use the [saved runs](../analysis/query-from-python.md).

## Related pages

- [Read events](read-events.md): list the events of a run or a session.
- [Events screen](../operator-ui/events.md): the filters and columns.
- [Event types](../reference/event-types.md): every type and its fields.
