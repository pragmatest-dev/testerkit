# Upgrade TesterKit

At the end of this page, a project runs on a newer TesterKit, and you know where its older results are. Before version 1.0, a new version can change the settings in your files and the format of saved runs.

TesterKit 0.8.0 supports upgrades from 0.7.0 on: results saved by 0.7.0 or newer open, and you change your own files and scripts. Paths are shortened.

## Upgrade

Try it on one computer first, not on a bench that is needed the same day.

1. Read the [changelog](https://github.com/pragmatest-dev/testerkit/blob/main/CHANGELOG.md) from your version on. Look for "Breaking".
2. When no test is running, stop `testerkit serve`, [back up the data](../data/manage-data.md#backup) and commit your project.
3. In the project's virtual environment, write down what is installed, then upgrade:

```bash
pip freeze > before-upgrade.txt
pip install --upgrade testerkit
testerkit --version
```

4. Run `testerkit validate`, correct what it lists, and go through [0.7 to 0.8](#07-to-08).
5. Run your tests [without hardware](../stations/run-without-hardware.md), then with a board you know is good.
6. Write the new versions to [`requirements.txt`](station-pc.md#installation) for the other computers.

To go back, use `pip install -r before-upgrade.txt` and the earlier commit of your project. Runs saved since the upgrade stay on disk, but an older version may not list them. TesterKit 0.6.0 shows none of the runs in the newer [data format](#old-results), and no message about them.

## Old results

The upgrade doesn't change or delete saved runs, events or channel recordings. 0.8.0 opens those saved by 0.7.0 or newer, and shows them under the [new names](#saved-names). No command converts anything. The first start builds the indexes again, and commands wait for that.

An older TesterKit that uses the same data folder doesn't read the files that 0.8.0 writes, so upgrade all computers that share one.

Runs saved by TesterKit 0.6.0 or older are not shown. The first `testerkit runs` says so:

```text
Restarting RunsDuckDBManager service (running instance is incompatible with this client)
Building the runs index: the files are being listed, 0 s
Building the runs index: all files read, 0 s
No test runs found.
1 run in data was written by an older TesterKit (data format 0.1) and is not shown. It is still on disk. See the upgrade notes.
```

The first three lines are normal after an upgrade: TesterKit restarts the background service that lists the runs, and waits while it [builds the new index](../data/manage-data.md#index-rebuild). "The upgrade notes" are this page.

These are refused runs: runs that this version can't show. `testerkit runs --refused` lists them with their serial numbers. They are missing from the metrics too, and [trying them again](../data/refused-runs.md#recover-refused-runs) doesn't help. **No command converts them.** `testerkit data prune` [keeps them](../data/manage-data.md#pruning) unless you add `--refused`. To look at them, install the old version in a virtual environment of its own, and use it in the project folder:

```bash
python3 -m venv old-testerkit
old-testerkit/bin/pip install "testerkit==0.6.0" "filelock<3.21"
old-testerkit/bin/testerkit runs --data-dir data
```

```text
Run ID     Started                    UUT Serial      Project              Station              Outcome
----------------------------------------------------------------------------------------------------------
af10246c   2026-12-25T22:58:59-0700   OLD1            old                  starter_station      passed
```

Replace `data` with your [data directory](../data/data-directory.md), the folder after `testerkit: results →` at the start of a run. On Windows, use `python` and `old-testerkit\Scripts\` in place of `python3` and `old-testerkit/bin/`. Version 0.6.0 doesn't start with a newer `filelock`, one of the packages it uses. Do this when no test is running, because each version restarts the [background service](../data/background-services.md) of the other.

## 0.7 to 0.8

### Retired settings

Run `testerkit validate` in the project folder. It lists what it finds in all files at once. A message that only follows from another one is left out, so **run it again until it ends with `0 failed`**. No command changes your files.

```text
testerkit.yaml failed
testerkit.yaml: dimensions: `dimensions:` is no longer a key
  Fix: rename it to `condition_names:`
testerkit.yaml: phases.production.require: `require:` is no longer a key; a phase has one yes/no setting per policy
  Fix: write instead, under phases.production:
    require_uut_serial_number: true
    ...
```

A key is the name of a setting. Change these:

| Where | 0.7 | 0.8.0 |
|---|---|---|
| `testerkit.yaml` | `dimensions:` | `condition_names:` |
| `testerkit.yaml` | `phases.<phase>.require: [...]` | one `true` or `false` per [policy](../profiles/policies.md), see below |
| `testerkit.yaml`, `channels:` and `stream:` | `sink_flush_interval`, `writer_flush_interval`, `push_max_wait`, `checkpoint_cadence` | `sink_flush_interval_seconds`, `writer_flush_interval_seconds`, `push_max_wait_seconds`, `checkpoint_interval_seconds` |
| retry of a step or test (also `testerkit_retry`) | `delay:` | `delay_seconds:` |
| retry of a step or test | `on: [...]` | `when: failed` or `when: errored`; leave it out to retry both |
| profile | `auto_confirm:` | `use_auto_answers:` |
| instrument definition | `connector_pin:` | `connector_pins:` |
| instrument definition `channels:`, part `pins:` | `CH1:4`, `"CH1, CH2"` | a list: `[CH1, CH2]` |

The settings `files.frame_push_max_rows`, `files.frame_push_max_wait` and `files.frame_push_queue_max` are removed; they did nothing. Delete these lines from `testerkit.yaml`.

The names of the policies are new too:

| 0.7 | 0.8.0 |
|---|---|
| `unit_serial_recorded` | `require_uut_serial_number` |
| `fixture_serial_recorded` | `require_fixture_serial_number` |
| `verify_limit_configured` | `require_limits` |
| `instruments_in_calibration` | `require_calibration` |
| `measurements_linked_to_spec` | `require_characteristics` |
| `required_inputs_recorded` | `require_inputs` |
| `bands_covered` | `require_band_coverage` |

A `require:` list replaced the defaults of its phase. Now a policy that you leave out keeps its default, so write `false` for each one that your list left out. `development` requires nothing by default, `require_limits` included. A pin alone no longer meets `require_characteristics`: each reading names a characteristic.

`validate` also refuses these. Make the change it names:

| Refused | Change |
|---|---|
| a station asset without `resource_name` for a role that has one in the station file | add the address of each role; `validate` lists them |
| a fixture in a test file or `conftest.py` with the name of an instrument of the station | rename it, such as `def my_dmm(dmm):` |
| a connection whose `net` differs from its pin's, or a characteristic on a pin that isn't under `pins` | write the pin's `net`; list the pin |
| `testerkit.yaml` inside `stations/`, `parts/` or another such folder | rename the file |
| a step's `test:` that names a test class | name one test: `file.py::Class::test_name` |
| a name under a step's `connections:` that no fixture has | use a fixture's name |
| a `characteristic` that the part doesn't have | use one of the part's |
| a sweep outside the bands of a characteristic, or `[]` | change the sweep or add a band |
| a swept value of another type than the default | write values of the default's type |
| `default_profile` without a file in `profiles/` | add the file or remove the key |
| `limit:` under `required_inputs:` | remove it, and ask in a step with `prompt:` to judge the answer |
| a negative `multi_site.child_grace_seconds` | 0 or more |
| a policy written as `"false"` or with no value | `true` or `false` |
| a prompt with an empty `message:` or `limit: {}` | write them or remove `limit:` |
| `low` above `high`, a negative tolerance, `guardband_pct` below 0 or above 100 on a two-sided limit, two tolerances | correct the number; keep one tolerance |
| an instrument channel or terminal that its definition doesn't list, such as `ch1` in the fixture of an `init` project | write the listed one, such as `"1"` |
| a `unit` on a DC or AC voltage or current, or a resistance, capability that is another quantity | correct the unit |
| a calibration date `cal_due` before `cal_last` | correct the date |
| a profile whose `fixture:` or `stations:` names nothing in the project | correct the name, or add the file |

`testerkit validate` names what it finds in your files. [Values that are refused](../configuration/validation.md#refused-values) describes more of them. A run also refuses one serial number for two sites: give each site its own, and take made-up serial numbers out of pytest's `addopts`.

### Part files

A band of a [part file](../parts/characteristics.md#bands) takes `low`, `high`, `nominal` and `typical`, each copied from the datasheet's column of that name. Change each band by what its number is in the datasheet:

| Before | Now |
|---|---|
| `value` that was a target, with `accuracy` or a tolerance in the limit | `nominal` |
| `value` that was a maximum, checked with `comparator: LE` | `high` |
| `value` that was a minimum, checked with `comparator: GE` | `low` |
| `range` | `low` and `high` |
| `qualifier`, also under `signals` | removed |

**Do not rename a maximum or minimum to `nominal`.** A nominal value alone judges nothing. A limit with `LE`, `LT`, `GE`, `GT`, `EQ` or `NE` on such a band stops the step with an error.

Check your limits too: a limit that only names a characteristic passed exactly the `value` before. With only `nominal` or `typical` in the band, the reading is now [not judged](../limits/limits.md#unjudged-readings). Instrument files don't change.

### Commands, options and variables

An old name is an error, mostly one that gives the new name. Change your scripts, `addopts` and CI:

| 0.7 | 0.8.0 |
|---|---|
| `--uut-serial`, `--uut-serials` | `--uut-serial-number`, `--uut-serial-numbers` |
| `--fixture-serial`, `--station-serial` | `--fixture-serial-number`, `--station-serial-number` |
| `--station`, `--fixture` | `--station-definition`, `--fixture-definition` |
| `testerkit fixture check --part` | `--part-definition` |
| `TESTERKIT_UUT_SERIAL`, `TESTERKIT_UUT_SERIAL_SITE_<n>` | `TESTERKIT_UUT_SERIAL_NUMBER`, `TESTERKIT_UUT_SERIAL_NUMBER_SITE_<n>` |
| `TESTERKIT_FIXTURE_SERIAL` | `TESTERKIT_FIXTURE_SERIAL_NUMBER` |
| `--auto-confirm`, `TESTERKIT_AUTO_CONFIRM` | `--use-auto-answers`, `TESTERKIT_USE_AUTO_ANSWERS` |
| `testerkit new-test NAME` | `testerkit test new NAME` |
| `testerkit daemon status`, `stop` | `testerkit service status`, `stop` |
| `testerkit daemon restart` | `testerkit service stop`; a service starts again when needed |
| `TESTERKIT_DAEMON_IDLE_TIMEOUT`, `_SPAWN_TIMEOUT`, `_CPU_CAP` | `TESTERKIT_SERVICE_IDLE_TIMEOUT_SECONDS`, `_SPAWN_TIMEOUT_SECONDS`, `_CPU_CAP` |
| `TESTERKIT_RUN_ORPHAN_TIMEOUT` | `TESTERKIT_RUN_ORPHAN_TIMEOUT_SECONDS` |
| `testerkit metrics summary` | `testerkit metrics yield` |
| `testerkit dialogs list`, `answer` | `testerkit prompts list`, `answer` |
| `testerkit prompts answer <id> --cancel` | `--stop` |
| `TESTERKIT_USE_AUTO_ANSWERS=cancel` | `stop` |
| `testerkit runs add-again` | `testerkit runs recover` |
| `testerkit data prune --type` | `testerkit data prune --store`, now required |
| `testerkit data index build --rebuild` | add `--store` |
| `testerkit data index prune` | `testerkit data index clean`. `prune` now means only deleting data |
| `testerkit data promote --with-events` | drop it: events are always carried |

`TESTERKIT_AUTO_CONFIRM` is no longer read and gives no message, so rename it. `TESTERKIT_USE_AUTO_ANSWERS` takes only `1`, `true`, `yes`, `on`, `0`, `false`, `no`, `off` or `stop`.

`TESTERKIT_MOCK_INSTRUMENTS`, `TESTERKIT_CHANNELS_SYNC_PUSH` and `TESTERKIT_UTC` take only `1`, `true`, `yes`, `on`, `0`, `false`, `no` or `off`. Another word is an error when a run or command reads it; `validate` doesn't report it.

The durations of `testerkit connect` and `testerkit forward` end in `-seconds`, such as `--interval-seconds`, and their variables in `_SECONDS`. **The ones that were in milliseconds now take seconds: divide the number by 1000.** `--help` lists them.

An unknown `--protocol` name, a `serve --port` above 65535, and `testerkit open` of a name the project doesn't have are errors. `testerkit forward --once` needs two runs to clear a repaired event file.

### Python code

Python uses the names of the saved data: the name that you read in a result is the name that you filter by. Change these in your scripts, tests and UUT provider, and in programs that read the answers of the metrics:

| Where | 0.7 | 0.8.0 |
|---|---|---|
| filters of `RunsQuery`, `StepsQuery` and `MeasurementsQuery` | `phase=`, `part=`, `station=`, `lot=`, `profile=`, `sequence=` | `test_phase=`, `uut_part_number=`, `station_hostname=`, `uut_lot_number=`, `profile_id=`, `sequence_id=` |
| `list_recent` | `serial=` | `uut_serial_number=` |
| `start_run` of the [results client](../integrations/results-client.md) | `uut_serial=`, `operator=` | `uut_serial_number=`, `operator_id=` |
| a run in Python, such as `context.run` | `run.id`, `run.profile` | `run.run_id`, `run.profile_id` |
| a run from `list_runs` or `get_run` | `test_run_id`, `operator` | `run_id`, `operator_id` |
| the unit, `context.run.uut` and `UUT(...)` | `serial`, `part_number`, `revision`, `lot_number` | `uut_serial_number`, `uut_part_number`, `uut_revision`, `uut_lot_number` |
| the rows of the [metrics](../analysis/metrics.md), in Python, `--json`, the HTTP API and the AI tools | `part`, `station`, `phase`, `sequence` | `uut_part_number`, `station_hostname`, `test_phase`, `sequence_id` |
| [`context`](../reference/python-context.md) | `params`, `get_param("vin", 5.0)`, `observations`, `get_observation("t")` | `inputs`, `inputs.get("vin", 5.0)`, `outputs`, `outputs.get("t")` |
| a `TestVector` | `params`, `observations` | `inputs`, `outputs` |
| the units, pins and sources on a `TestVector` | `param_units`, `param_source_methods`, `observation_units`, `observation_pins`, `observation_source_methods` | `input_units`, `input_source_methods`, `output_units`, `output_pins`, `output_source_methods` |

`context.inputs` and `context.outputs` are read-only. `dict(context.inputs)` gives a copy that you can change or save as JSON. `context.changed` is now `False`, with a warning, for a name the test never set; before, it was `True` once.

An old keyword is an error that gives the new one:

```text
TypeError: list_recent() no longer takes 'serial'; use 'uut_serial_number'
```

So is an old name in `UUT(...)`, and reading an old one, such as `row.part`:

```text
AttributeError: YieldRow has no 'part'; it is now 'uut_part_number'
```

Some options and environment variables of `pytest` and `testerkit` have new names too, such as `--station-definition` and `--uut-serial-number`. An old one is an error that gives the new one.

Change these too:

| 0.7 | 0.8.0 |
|---|---|
| `measurement.timestamp` | `measurement.measured_at` |
| `record.calibration.due_date`, `last_cal` | `.due`, `.last` |
| `PromptCancelledError` | `PromptStoppedError` |
| `ask(stand_in=...)` | `ask(auto_answer=...)` |
| `InstrumentInfo(serial=...)` of a [discovery plugin](../integrations/extension-points.md), `info.serial` | `InstrumentInfo(serial_number=...)`, `info.serial_number`; your driver's own `serial` is read as before |
| the `sync` fixture, `station.sync()` | removed: take the `sync` argument out |
| `json.loads(value)` on what `channels.live` or `channels.window` give | `value`: the values themselves, as `channels.query` gives them |
| `next(context.connections)` | `next(iter(context.connections))` |
| `len(connections)`, `connections.keys()`, `if connections:` in a test whose loop is an error | they are the same error: give the test a connection (`characteristics:`, `connections:` or a fixture), or remove the check |

`pins["VOUT"]` gives the connection, not the instrument, and `pins.channel()` is gone:

```python
# 0.7
pins["VOUT"].measure_dc_voltage(pins.channel("VOUT"))

# 0.8.0
vout = pins["VOUT"]
vout.instrument.measure_dc_voltage(vout.instrument_channel)
```

- A test that takes `connections` gets a fixture chosen as one that takes `pins` does. If several fit, name one with `--fixture-definition` or `default_fixture`.
- A fixture of yours named `context`, `part` or `station_config` no longer changes what TesterKit does. Choose with `--station-definition`, `--fixture-definition`, `--uut-part-number` or `--mock-instruments`.
- `measure` and `verify` in a pytest fixture, `setup_method` or `setUpClass` are an error. Take the reading in the test.
- `verify` and `measure` with a curve are an error: save it with `observe`. `Waveform` and `XYData` refuse an argument they don't know.
- In the results client and the test harness, a limit that can't judge, such as `nominal` alone, raises `ConfigError`. Add `low`, `high` or `comparator="EQ"`, and in the results client, call `abort()` when an error stops your script.

`context` and the [fixtures](../reference/pytest-fixtures.md) use the same names for the same things. In your tests and `conftest.py`, rename the fixtures `station_config` to `station` and `fixture_config` to `fixture`, and `get_limit(name)` of `context` to `context.limits.get(name)`. `context.limits` now gives each limit worked out, as `verify` uses it, not as written.
### Switch routes

TesterKit closes a [route](../fixtures/routes.md) only where the test says so. In 0.7, the first use of a connection's `instrument` closed it. Now that use, and saving a reading for the connection, is an error while the route isn't closed. `validate` doesn't report it. Put the use inside a block:

```python
def test_output(pins, routes, verify):
    with routes.for_pin("VOUT"):
        vout = pins["VOUT"]
        verify("v_out", vout.instrument.measure_dc_voltage(), connection=vout)
```

A cleanup that switches a supply off through its connection is now refused once the `with` block has ended. Switch outputs off through the instrument itself, such as `psu`, which is not checked; don't close the route again onto a live supply.

`fixture_manager.route(role)` closes no route either: it raises while the route of the loop's connection isn't closed, so call it inside the block.

`routes.activate`, `deactivate`, `deactivate_all` and `active_routes` are now `routes.close`, `open`, `open_all` and `closed_routes`.

### Driver calls

A call to your driver is no longer recorded ([What is recorded](../stations/recorded-calls.md)). New runs have no channels named after your driver's methods, such as `dmm.voltage`, and no `instrument.set` or `instrument.configured` events. A dashboard, script or page that reads one gets nothing new. Custom observers (`testerkit.observers` entry points) get no calls any more. Record what you need:

```python
channels.write("dmm.voltage", dmm.measure_voltage(), instrument_role="dmm")
```

or `observe("v_rail", dmm.measure_voltage())` in a test. Channels and events that 0.7 saved still open.

`station.configure` of `connect()` is gone: call your driver, such as `station.instrument("psu").set_current_limit(0.5)`.

A run lists only the instruments it connected. In 0.7 it listed every instrument of the station.

In a run, `connect()` refuses a mock in a phase with `require_real_hardware`, as `instrument()` does.

### Inputs after a reading

`context.configure` after a `verify`, `measure` or `observe` in the same step or vector is an error. Before, the earlier readings were saved with the new value. Move the call above the first reading, or use a [sweep](../tests/sweeps.md) to measure at several values.

### Results client and test harness

`verify` judges and `measure` only records, as in a test.

| 0.7 | 0.8.0 |
|---|---|
| `step.measure("v", 3.31, low=3.2, high=3.4)`, `vector.measure(...)` | `step.verify(...)`, `vector.verify(...)`; `measure` with a limit is an error |
| `harness.measure("v", 3.31)` with a limit in `limits` | `harness.verify("v", 3.31)`: **`measure` no longer judges, and gives no error** |
| a `TestHarness` function that returns `[3.31, 0.15]`, named after the limits in order | return `{"v_rail": 3.31, "i_in": 0.15}`; a list is saved as one output and not checked |

### Queries

0.8.0 brings the queries of the HTTP API, the AI tools and the commands closer together. Change the scripts and programs that read these:

| Where | 0.7 | 0.8.0 |
|---|---|---|
| `testerkit runs --json` | a list of runs | an object with the list under `runs`, and `total` |
| `testerkit runs --refused --json` | a list of runs | an object with `summary` and `runs` |
| answers of events and sessions | `count`, the number of entries returned | `total`, the number that match the filters |
| `GET /api/active` | had `count` | only `active_runs` |
| times in `testerkit runs --json` | `2026-12-25 20:41:19-07:00` | `2026-12-25T20:41:19-07:00` |
| `testerkit_runs` action `get` | `{"run": {...}}` | the run with its steps and readings, as `GET /api/runs/{run_id}` returns it; an unknown run is an error |
| `testerkit metrics pareto` | `--top` | `--top-n` |
| filter of events over HTTP, MCP and in Python | `role` | `instrument_role` |
| `testerkit events` | `--role` | `--instrument-role` |
| answers about matching, requirements and capabilities | `part_id`, `station_id`, `fixture_id` | `part_definition`, `station_definition`, `fixture_definition` |
| a channel in `testerkit channels --json`, the HTTP API and MCP | `last_updated` | `last_updated_at` |
| an instrument that `testerkit discover --json`, the HTTP API or MCP found | `serial` | `serial_number` |
| the raw readings of a cell (`input-set-values`) | `outcome`, `--outcome` | `measurement_outcome`, `--measurement-outcome` |
| the list of files over HTTP | `GET /api/files/catalog` | `GET /api/files` |
| a file over HTTP, also a `Range` of it | `GET /api/files?uri=...` | `GET /api/files/content?uri=...` |

`GET /api/files/catalog` answers with the new address. **`GET /api/files?uri=...` doesn't: it now lists the entry of that file instead of sending the file,** so look for it in your programs.

In the serial number of a run filter, `*` now stands for any characters, as in `A-1*`.

An old option or parameter is an error that gives the new one.

The **Live Run** page of `testerkit serve` is gone: a run's page, under **Results**, shows it while it goes on, and an old `/live/<id>` address leads there. A page of your own that used `create_channel_values_panel`, `create_event_timeline` or `create_instrument_activity` from `testerkit.ui.components` has to draw its own.

### Channel files and links

A [channel file](../reference/channels-schema.md#file-name) is now named `{name}_{session}-{writer}_{n}.arrow`, with `n` from 0; 0.7 named it `{name}_{session}.arrow`, then `_001`. A program that picks files by name has to change. A `channel://` link ends with `writer_key`. Files and links saved by 0.7 are still read. If you go back to 0.7.x, it doesn't see the channel files that 0.8.0 wrote.

### Same file, different behaviour

**`validate` doesn't report these.** Check each one that applies to you.

| Now | To keep what 0.7 did |
|---|---|
| A sequence stops at the first step that errors, such as on an exception or an empty reading. | Write `on_error: continue` at the top of the sequence or profile. |
| A serial number that nobody gave is saved empty, not as `UUT001`. | Give `--uut-serial-number UUT001`. |
| A run is no longer relabelled `development`. By default, a run of another phase doesn't start with mocks or auto answers. | Add `--test-phase development`. |
| `pytest.fail()`, and a `pytest.raises` or `pytest.warns` that gets nothing, is `failed`, not `errored`, so a sequence goes on. | Write `on_fail: stop` on the step. |
| Test paths, such as `pytest tests/test_rail.py`, narrow `default_sequence` instead of turning it off. | Add `--no-sequence`; outside `development`, also `--test-phase development`. |
| A `limit=` in a `verify` call is a default. A limit in a sequence or profile replaces it. | Take the limit out of the file. |
| A test that only uses `measure` with a limit is `done`, not `passed`, so its yield can drop. | Use `verify`. |
| `guardband_pct` also applies to a limit with one end and no `comparator`. | Remove it from that limit. |
| `connect()` follows `mock_instruments` as a run does. | In a script of its own, write `connect(mock=False)` for real instruments. In a test run, leave `mock` out. |
| `TESTERKIT_MOCK_INSTRUMENTS=true` turns mocks on. It turned them off. An empty variable is not set. | Unset it. |
| A run started in a folder inside the project, such as `tests/`, uses the project's settings. `connect()` uses this computer's station asset. | Check the addresses, limits and `mock_instruments` it now uses. |
| A value in a profile's `steps:` or on a sequence step stops a weaker sweep of that name. | Remove the fixed value. |
| In a plain pytest run, a profile's `mocks` and `sweeps` for a test replace the code's. | List all of them in the profile. |
| A profile's `roles:` for a step changes the step's roles name by name. | Write `name: null` for each role to drop. |
| `on_fail: null`, or `on_fail:` with nothing after it, cancels an inherited setting. | Delete the line. |
| `on_fail` at the top of a profile needs a sequence. | Add `sequence:`, or use `pytest -x` in place of `on_fail: stop`. |
| Outside `development`, an AI agent's own answer is refused, also with mock instruments. | Write `require_operator_answers: false` under that phase. |

These change results, with no setting to turn them back. The limits are in [Limits and numbers](#limits-and-numbers).

**Runs and yield**

- A loop over `connections` visits every connection, also the second loop in a test. Checks that were skipped now run and can fail.
- A test or sequence step that names a `unittest.TestCase` saves a failure as `failed` or `errored`, not `done`.
- A `vectors` loop saves a vector that passed a reading and then raised as `errored`, `failed` or `terminated`.
- Without a sequence, tests with one name in different files are different steps.
- A test class inside a class is a step of the outer one. Change a profile key that names it.
- A step that sets a swept name in its own `params:` saves the value the test got, and judges at it.
- A test that takes `vectors` gets `parametrize` values as pytest gives them. A `pytest.param` value is a new condition.
- A test argument or sweep named like a limit field, such as `limit_low`, is a condition like any other.
- In a `vectors` loop, a `skip` mark on a value leaves that value out. Any other mark there is an error.
- A `-k` choice in a sequence also matches the name of the step's test.
- In the test harness, the last try of a retried vector counts: a pass on retry clears the failure.
- The results client saves an exception that leaves a step as `failed` or `errored`. A run in which nothing was judged is `done`.

**Limits**

- A `when:` name in the bands of a part or limit that no param or sweep supplies is an error.
- A plain dictionary in `TestHarness(limits=...)` now judges the reading.

**Prompts**

- A value for a `required_inputs` choice, from an option or variable, has to be one of its `choices`.
- A site of a multi-site run reads its standard input from a pipe.

**Stations and fixtures**

- A test or script waits, or raises, for an instrument that another program holds. It no longer opens it.
- A test that takes `connections` has the instruments of its step connected before it starts. One that is offline stops the run.
- With `require_calibration`, `instrument("dmm")` is checked like an instrument taken as an argument.
- `channels:` in `testerkit.yaml` now also applies to `pytest`.
- `-n` with a fixture of several sites is refused.
- When sites share an instrument, a test can't take `instrument` or `instruments`: take it by name.
- `station check` fails a role without a driver when nothing answers `*IDN?`. Give the role a `driver`.
- `testerkit match` can answer differently, such as `incompatible` for `compatible`. It compares bands and conditions, and lets one meter channel serve several characteristics.
- A run whose start folder and pytest root folder are in two projects doesn't start. Nor does one with a station or fixture path into another project.

**Scripts**

- A script that uses `connect()` and gets `kill` runs its `finally` with the instruments still connected. It exits with a code other than 0.
- A warning for a second `observe` of one name with another value stops the test, if your pytest settings turn warnings into errors.

### Limits and numbers

These change what a file means. Check them even when `validate` passes:

- **A number with an exponent is a number.** An unquoted `1E05` or `2.5e1` was text, also under `when:`, `params`, `sweeps` and as the answer of a prompt. Put a text that looks like a number in quotes, such as a part number or an answer.
- **A limit only judges.** A limit that names a characteristic no longer adds its pins to a test's loop, and reserves no instrument. A step or test whose loop relied on it lists the characteristic (`characteristics:`, `testerkit_characteristics`), or loops over `connections.for_characteristic(...)`. A step that lists several characteristics and judges each with its own limit loops over `connections.for_characteristic(...)`, or the loop stops at the first connection of another one. A limit with only a tolerance no longer takes the characteristic of another limit: name it, unless the measurement has the characteristic's name or the test lists only that characteristic. `testerkit validate` can't see a plain loop that relied on a limit, since it doesn't run the test: the step is errored when it runs.
- **A loop gives only connections that measure the characteristic.** A step or test that lists `characteristics:` and `connections:` looped over a connection whose `function` was another, such as a voltmeter for `dc_current`, and saved the reading as the current. The loop now leaves it out, and is an error where none of the listed ones fits. List the connection that measures it, or leave `function` off the connection when it measures the characteristic another way. A connection taken by name is as before. See [Connections](../fixtures/connections.md).
- **A band takes only `unit` from the fields beside `bands`.** It took `characteristic`, `comparator` and the tolerance too. State them in each band. What stays beside `bands` has to be a limit that can judge, or `unit` alone. A reading can change its verdict. See [Bands](../limits/bands.md).
- **A band of a part file judges by itself only with `low`, `high`, or `nominal` and `accuracy`.** A `nominal` alone needs a tolerance in the limit. `EQ` or `NE` on a band without `nominal`, such as one with only `low` and `high`, stops the step with an error.

Units are now converted when they differ only in the prefix:

- **A reading can change its verdict.** 0.06 V against a limit of 50 mV passed, and now fails. So does a part's `accuracy` or `tolerance_abs` in mV, which was read as volts.
- **Two units that don't convert are an error,** such as V and A, in a file or at the reading. So is a tolerance in `K` on a value in `degC`, or in `dB` on a value in `dBm`: write it in the unit of the value.
- **An unknown unit beside a limit is an error,** also in a call.
- **A reading without a unit under limits that state two is an error,** and the part's unit is one of them. A reading without a unit under a tolerance or guardband in `mV`, on a part in `V`, is now an error: write `unit=` in the call. This also holds for another reading in the same test: in a test of `rail` (V), marked with `testerkit_characteristics`, `v_ripple` under a limit in mV needs `unit=`.
- **Numbers beside `characteristic` are in the part's unit** when the limit states none. With a part in `mV`, 0.07 V passed `{characteristic: ripple, high: 0.08}` and now fails, because 0.08 is read as mV.
- **A `unit` beside `callable`, or beside `characteristic` alone or with only `tolerance_pct`, is refused.** Remove it.

See [Units](../limits/units.md).

These are now refused, when the file loads or when the line runs. `validate` names those in files and markers:

| Refused | Write instead |
|---|---|
| a number as `nominal` alone, without `comparator: EQ` or `NE` | add the comparator, or a tolerance |
| an empty limit, or a `verify` call with only a unit or a `characteristic` | `low`, `high` or `nominal` |
| `low`, `high`, a tolerance or a guardband beside `EQ` or `NE` | remove them |
| `low`, `high`, `nominal`, a tolerance, `characteristic` or `comparator` beside `callable` | remove them |
| a number as the answer of a text or choice prompt | the answer in quotes |
| a tolerance with no `nominal` and no characteristic, also none from the measurement's name or the test | add one of the two |

### Pins of readings

In 0.7, a reading with the name of a characteristic got a pin from its name: the `designator` of the characteristic's pin, such as `TP2`, with the fixture connection, instrument and channel at that pin. From 0.8.0, a reading gets these only in a loop over connections or with [`connection=`](../fixtures/use-connections.md). Without either, they are empty. The characteristic and the limit are as before.

The pin is part of what makes readings [one history](../analysis/comparable-results.md), so such a reading starts a new one once: the 0.7 readings have the designator, the 0.8.0 readings have no pin, and Ppk and the charts count them apart. This happens to a reading that 0.7 saved outside a loop, named as a characteristic with a pin, and to each such reading of the [test harness](../reference/python-harness.md). With `connection=` it is saved under the pin's name in the part file, such as `TP_VOUT`, so it joins the old history only where the name and the designator are the same. A loop saved the name already.

### Sequence steps with unittest

A step that names a method of a `unittest.TestCase` runs it [as pytest does](../sequences/steps.md#test-target). Before, `setUp` and `setUpClass` didn't run, and the method got pytest fixtures as arguments. Now:

- An argument such as `verify` or `context` is refused before the first step. Take it with an [autouse fixture](../sequences/steps.md#test-target).
- `setUp`, `tearDown` and `setUpClass` run, so code in them that switches equipment now switches it.
- A step can end differently: an error in `setUp` is `errored`, and `@unittest.skip` is `skipped`.

### Projects made with testerkit init

- `testerkit init` of 0.7 wrote `filterwarnings = ["ignore::pytest.PytestReturnNotNoneWarning"]` into `pyproject.toml`, which hides pytest's warning about a test that returns a value. Such a value is not saved or checked. Delete the line to see the warning.
- `testerkit init` with a `--tier` or `--starter` other than the project's own now refuses and changes nothing. Make the other kind of project in a new folder.

### Project names

A run's project name is the `name` in `testerkit.yaml`, and no longer a name taken from the git address or the folder. A run without a `testerkit.yaml` is saved without one, and lists show a dash. Runs saved before keep their name: filter for that name to see them, or write it into `testerkit.yaml`.

### Sequence params without a value

A sequence param declared without a value, such as `supply:`, has to be given one. Before, the test got `None`. Now a run stops before its first step if a step that is going to run refers to it. Give it a default, or [pass it from the calling sequence](../sequences/parameters.md#values-from-the-caller).

### Time limits

`timeout_seconds` on a step or sequence is new in 0.8.0, so no file from 0.7.0 changes its meaning. It [limits what it is written on](../sequences/timeouts.md#time-limit): at the top of a sequence or profile it is the time for the whole sequence, not for each step.

### Run files

Every run file is now saved in `data/runs/<date>/`. The runs of `pytest` that 0.7 saved stay in `data/runs/runs/`. They are still listed, pruned, promoted and uploaded, but scripts that look there have to change.

On a computer that sends its data to a server, restart `testerkit forward`. It now also uploads the runs saved through `TesterKitClient`, including those that 0.7 never sent. Once they are on the server, `testerkit data prune` deletes the old ones like any other run, where 0.7 always kept them. A deletion can't be undone, so run it with `--dry-run` first. The prune also keeps the files and channels that were not sent, which 0.7 deleted by age. Files that every `forward` leaves out with `--no-files`, and channels with `--no-channels`, are still deleted by age. `forward` records that on its next pass, so run it once before you prune.

The first `forward` after the upgrade reads every date folder of channels once, and sends those that it has no note of. The server takes each sample once. A channel file that 0.7 passed over because it could not be read counts as sent, since 0.7's list says so. To send recordings that ran for days and that 0.7 missed, run `testerkit forward --once --full-check`.

If `files.backend` is set, `testerkit forward` now uploads the files saved there. 0.7 sent none of them: the first pass reads every date folder of that place.

### Running programs

Stop every program that runs TesterKit 0.7 before you use 0.8: `testerkit serve`, `testerkit mcp serve` (also the one your editor or AI assistant started), `testerkit forward` and long test scripts. A 0.7 program stops the services of 0.8 and starts its own, and lists of runs can then come back empty. From 0.8 on, an older program leaves a newer service running and says which program to restart.

### Saved names

Data saved by 0.7 opens under the new names. Change the filters, scripts and tools that read them:

| What | 0.7 | 0.8.0 |
|---|---|---|
| time of a measurement | `timestamp`, `measurement_timestamp` | `measured_at` |
| value of an input or output | `value_double`, `value_text`, `value_timestamp` | `value_float`, `value_str`, `value_datetime` |
| `value_type` | `scalar:float`, `scalar:int`, `scalar:bool`, `scalar:str`, `scalar:datetime`, `list` | `float`, `int`, `bool`, `str`, `datetime`, such as `list[float]` |
| durations | names ending in `_s`, such as `duration_s` | the same names ending in `_seconds` |
| event types | `test.step_started`, `fixture.instrument_connected` and others | `step.started`, `instrument.connected`; see the [events](../reference/event-types.md) |
| prompts | `dialog.opened`, `dialog.responded`, `dialog_id` | `prompt.opened`, `prompt.answered`, `prompt_id` |
| attempt in the events of a step | `retry` | `step_retry` |
| attempt in the events of a vector, a measurement and an output | `retry` | `vector_retry` |
| events `route.closed` and `route.opened` | `connection_name` | `fixture_connection` |
| role in the events `instrument.*`, and the column of it in the table `events` | `role` | `instrument_role` |
| event `instrument.identity_verified`, in `expected` and `actual` | `serial` | `serial_number` |

An event type that doesn't exist is an error that names the closest one in `testerkit events`, the HTTP API, the AI tools and the UI; `EventStore.events` in Python gives an empty answer with a warning. That includes four that nothing ever wrote: `fixture.uut_scanned`, `fixture.calibration_warning`, `diagnostic.warning` and `diagnostic.error`. The fields `row_counts` and `site_names` of two events are gone too.

A tool of your own that reads run files of both versions, such as DuckDB or pandas with its default settings, shows the renamed fields of one version as empty, without a warning. Read one file at a time, and take the new name or else the old one:

```python
import pyarrow.parquet as pq

for row in pq.read_table(path).to_pylist():
    for reading in row["measurements"] or []:
        measured_at = reading.get("measured_at") or reading.get("timestamp")
```

### Results, exports and metrics

Figures from the same runs can differ. Don't compare them with figures from 0.7:

- **Yield** counts a unit's first attempt ever, in each part, phase and sequence. A unit that went through several is good only if it passed each. In yield, retest rate and time loss, a production run that errored before its first reading hides development runs.
- **Retest rate** counts any further passed, failed or errored run of the same unit, phase and sequence, on any day and station.
- **Time loss** includes runs without a reading. Rolled throughput yield is 0% when a step failed or errored and never passed.
- **Ppk** has one row per step and set of conditions, with each unit's first reading (`--readings` changes that), and converts units. DPPM is gone.
- `--since` and `--until` count runs by when they started, and an `--until` date includes its day. For the old result of `testerkit runs --until`, give the time, such as `2026-12-28T00:00:00`.
- **Connected (s)** on the Assets tab counts each connection once. **UUT History** lists runs with the same serial number and part number.

A computer's name is called **Hostname**, and **Station** is only a station that someone set up:

- The [metrics](../analysis/metrics.md) and the **Measurements** screen count by the hostname and the station definition, so two station files on one computer have a row each. Runs without a station file have an empty station definition.
- In `testerkit metrics yield` the column **Station** is now **Hostname**, with **Station definition** beside it. The other metrics tables have both too.
- Lists of runs, the run page, `testerkit show` and reports leave **Station** empty for a run without a station, and show the computer's name as **Hostname**.
- A cell for the raw readings that you saved has no `station_definition`: choose it again from the answer of `input-set-cells`.

The Grafana dashboards change when you run [`testerkit grafana setup`](../integrations/grafana.md#setup) again: the line of **First-Pass Yield Over Time** is now the first-pass yield, and **Overall Yield** is called **Pass Rate**. Save your own changes to a dashboard under another name first.

Programs that read exports and reports:

- A program that reads runs itself leaves out those with `run_rehearsal` true.
- `testerkit export <session id>` writes one file per run. The JSON export has a vector for each pass and attempt. The export CSV has a new column `step_target`. In the exports and the report's CSV, `step_retry` and `vector_retry` replace `retry`. In JSON, the unit's `serial` is now `serial_number`. The report's CSV renames `nominal` to `limit_nominal` and adds `limit_comparator`.
- A skipped test is `skipped` with its reason, not never run. A run with an event that can't be read is `Not saved`.
- Each step of an export has its own outcome. MDF4 and HDF5 keep every vector. Exports hold the values that `observe` saved in a test without conditions, so there can be more `output_` columns.
- A value from a sequence's or profile's `params` or `sweeps` is saved with the source `config`, not `code`. An answer that an agent sent is `agent` or `agent_relayed`.
- `uut_identity_source` says `operator`, `agent_relayed`, `agent`, `config` or `reported`, no longer `entered`. A number given by an option or a variable in a CI job is `config`. Runs saved before still say `entered`, so a filter for `operator` doesn't find them.
- Repeats of a `vectors` loop by a fixture's `params` have their own vector numbers, not retries.
- A whole number above 2⁵³ is given out exactly.
- Queries during an index build wait. Python raises `testerkit.IndexNotReadyError` after 60 seconds without progress.
- `testerkit show` and reports say `not_started` in place of `never_ran`. The HTML and PDF reports have one `Limit` column.
- `validate --json` says `passed` or `failed` in place of `OK` and `FAIL`.
- `testerkit data prune` keeps the runs that this version can't show: add `--refused` to delete them. It deletes nothing when a run folder can't be read.
- With `files.backend` elsewhere, a second file of the same name gets `_2` and doesn't replace the first.

On the operator screens, the Launch page shows the profile the run will use and doesn't start with an empty required input. The Events page reads **Since** in the browser's time zone. The part editor refuses pasted columns in another unit.

### STDF files

[STDF files](../reference/export-formats.md#stdf) have other test numbers, bins and flags. Set up again the programs that read the files. A `development` run has `MODE_COD` `D`, not `P`. Don't put old and new files into one analysis: the same test has two numbers there, and bin 1 means two different things.

[Characters outside ASCII](../reference/export-formats.md#characters) are written differently: a serial number such as `SN-µ1` was `SN- 1` and is `SN-<U+00B5>1`, and the unit `µV` was `V` and is `uV`. Change what matches these texts, and export the runs again whose files hold such text.

A sweep over numpy integers or `float32` values starts a new history once: older runs hold the text `np.int64(5)` where newer runs hold the number 5.

### HTTP API and AI agents

| 0.7 | 0.8.0 |
|---|---|
| `value`, `unit`, `outcome` of a reading of a run | `measurement_value`, `measurement_unit`, `measurement_outcome` |
| `GET /api/events?type=` | `?event_type=` |
| `GET /api/metrics/summary`, `action="summary"` | `/api/metrics/yield`, `action="yield"` |
| `/api/dialogs`, `.../respond`, `testerkit_dialogs` | `/api/prompts`, `.../answer`, `testerkit_prompts` |
| `auto_confirm` in a launch request | `use_auto_answers` |
| `testerkit_runs` action `try_adding_again` | `testerkit runs recover` |
| `GET /api/discover` | `POST /api/discover` |
| an empty answer for a channel that doesn't exist | `404`, and an error in MCP |

- `cancelled` in an answer is `stopped`. A step that calls a sequence has `kind: sequence`. The sources of profile settings have underscores, such as `profile_default`.
- A save needs the `version` that `get` returns, and changes only the fields you send; `null` removes one.
- An agent's start says in `relayed` which serial numbers, part number and inputs a person gave; `[]` for none. An agent's answer to a prompt needs `answered_by`: `agent_relayed` or `agent`. Send it over HTTP too, or the answer is saved as the operator's.
- `file_path` is no longer in the answers about steps and measurements.
- Reading, validating and saving over HTTP work only on the project the server was started in.

### Packages

0.8.0 needs FastAPI 0.130 or newer and NiceGUI 3.5 or newer. Scanning for NI instruments needs `pip install "testerkit[ni]"` and NI System Configuration. A network scan gives VISA addresses such as `TCPIP::<ip>::INSTR`.

## Editor schemas

Your editor checks the YAML files against schemas, which stay as they were. Until you update them, it can mark a correct new setting as wrong:

```bash
testerkit schema refresh
```

This rewrites `.vscode/settings.json`. Read [Schema updates](../configuration/editor-support.md#schema-updates) first if you changed that file.

## Related pages

- [Refused runs](../data/refused-runs.md): other reasons why a run isn't shown.
- [Validation](../configuration/validation.md#retired-keys): how to read a message.
- [Station PC](station-pc.md#updates): bring the new version to a bench.
