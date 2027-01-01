# Upgrade TesterKit

At the end of this page, a project runs on a newer TesterKit, and you know where its older results are. Before version 1.0, a new version can change the settings in your files and the format of saved runs.

The output is from a project made with TesterKit 0.6.0, then opened with a version that uses the data format of 0.7. Paths are shortened.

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

4. Correct the [retired settings](#retired-settings).
5. Run your tests [without hardware](../stations/run-without-hardware.md), then with a board you know is good.
6. Write the new versions to [`requirements.txt`](station-pc.md#installation) for the other computers.

To go back, use `pip install -r before-upgrade.txt` and the earlier commit of your project. Runs saved since the upgrade stay on disk, but an older version may not list them. TesterKit 0.6.0 shows none of the runs in the newer [data format](#old-results), and no message about them.

## Old results

The upgrade doesn't change or delete saved runs. A version lists only runs in the data format it reads, though. TesterKit 0.6.0 writes format 0.1, and 0.7 writes and reads 0.2. Within one format, an upgrade only adds columns, which are empty in older runs. A new number means that columns were renamed or removed, or have another meaning. The first `testerkit runs` after the upgrade says so:

```text
Restarting RunsDuckDBManager service (running instance is incompatible with this client)
Building the runs index: the files are being listed, 0 s
Building the runs index: all files read, 0 s
No test runs found.
1 run in data was written by an older TesterKit (data format 0.1) and is not shown. It is still on disk. See the upgrade notes.
```

The first three lines are normal after an upgrade: TesterKit restarts the background service that lists the runs, and waits while it [builds the new index](../data/manage-data.md#index-rebuild). "The upgrade notes" are this page.

These are refused runs: runs that this version can't show. `testerkit runs --refused` lists them with their serial numbers. They are missing from the metrics too, and [adding them again](../data/refused-runs.md#adding-again) doesn't help. **No command converts them.** `testerkit data prune` [keeps them](../data/manage-data.md#pruning) unless you add `--refused`. To look at them, install the old version in a virtual environment of its own, and use it in the project folder:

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

## Retired settings

A setting that the new version no longer has is an error, and a run that reads the file doesn't start. `testerkit validate` shows where. This station file has the name that 0.6.0 used for an instrument's address:

```text
stations/starter_station.yaml failed
stations/starter_station.yaml: instruments.psu.resource: `resource` is no longer a key here
  Fix: use resource_name
```

A key is the name of a setting. Change it in the file:

```yaml
# stations/starter_station.yaml (under instruments:)
psu:
  type: psu
  resource_name: TCPIP::192.168.1.100::INSTR
```

`validate` can name only the first problem in a file, so repeat it until it ends with `0 failed`. No command changes the files for you. If a message names no replacement, look in the changelog.

## Part files

From 0.8.0, a band of a [part file](../parts/characteristics.md#bands) takes `low`, `high`, `nominal` and `typical`, each copied from the datasheet's column of that name. Change each band by what its number is in the datasheet:

| Before | Now |
|---|---|
| `value` that was a target, with `accuracy` or a tolerance in the limit | `nominal` |
| `value` that was a maximum, checked with `comparator: LE` | `high` |
| `value` that was a minimum, checked with `comparator: GE` | `low` |
| `range` | `low` and `high` |
| `qualifier`, also under `signals` | removed |

**Do not rename a maximum or minimum to `nominal`.** A nominal value alone judges nothing. A limit with `LE`, `LT`, `GE`, `GT`, `EQ` or `NE` on such a band stops the step with an error.

Check your limits too: a limit that only names a characteristic passed exactly the `value` before. With only `nominal` or `typical` in the band, the reading is now [not judged](../limits/limits.md#unjudged-readings). Instrument files don't change.

## Python names

From 0.8.0, Python uses the names of the saved data: the name that you read in a result is the name that you filter by. Change these in your scripts, tests and UUT provider, and in programs that read the answers of the metrics:

| Where | 0.7 | 0.8.0 |
|---|---|---|
| filters of `RunsQuery`, `StepsQuery` and `MeasurementsQuery` | `phase=`, `part=`, `station=`, `lot=`, `profile=`, `sequence=` | `test_phase=`, `uut_part_number=`, `station_hostname=`, `uut_lot_number=`, `profile_id=`, `sequence_id=` |
| `list_recent` | `serial=` | `uut_serial_number=` |
| `start_run` of the [results client](../integrations/results-client.md) | `uut_serial=`, `operator=` | `uut_serial_number=`, `operator_id=` |
| a run in Python, such as `context.run` | `run.id`, `run.profile` | `run.run_id`, `run.profile_id` |
| a run from `list_runs` or `get_run` | `test_run_id`, `operator` | `run_id`, `operator_id` |
| the unit, `context.run.uut` and `UUT(...)` | `serial`, `part_number`, `revision`, `lot_number` | `uut_serial_number`, `uut_part_number`, `uut_revision`, `uut_lot_number` |
| the rows of the [metrics](../analysis/metrics.md), in Python, `--json`, the HTTP API and the AI tools | `part`, `station`, `phase`, `sequence` | `uut_part_number`, `station_hostname`, `test_phase`, `sequence_id` |

An old keyword is an error that gives the new one:

```text
TypeError: list_recent() no longer takes 'serial'; use 'uut_serial_number'
```

So is an old name in `UUT(...)`, and reading an old one, such as `row.part`:

```text
AttributeError: YieldRow has no 'part'; it is now 'uut_part_number'
```

Some options and environment variables of `pytest` and `testerkit` have new names too, such as `--station-definition` and `--uut-serial-number`. An old one is an error that gives the new one.

## Queries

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
| the raw readings of a cell (`input-set-values`) | `outcome`, `--outcome` | `measurement_outcome`, `--measurement-outcome` |

An old option or parameter is an error that gives the new one.

## Limits and numbers

From 0.8.0, these change what a file means. Check them even when `validate` passes:

- **A number with an exponent is a number.** An unquoted `1E05` or `2.5e1` was text, also under `when:`, `params`, `sweeps` and as the answer of a prompt. Put a text that looks like a number in quotes, such as a part number or an answer.
- **A limit only judges.** A limit that names a characteristic no longer adds its pins to a test's loop, and reserves no instrument. A step or test whose loop relied on it lists the characteristic (`characteristics:`, `testerkit_characteristics`), or loops over `connections.for_characteristic(...)`. A limit with only a tolerance no longer takes the characteristic of another limit: name it, unless the measurement has the characteristic's name. `testerkit validate` can't see a plain loop that relied on a limit, since it doesn't run the test: the step is errored when it runs.
- **A loop gives only connections that measure the characteristic.** A step or test that lists `characteristics:` and `connections:` looped over a connection whose `function` was another, such as a voltmeter for `dc_current`, and saved the reading as the current. The loop now leaves it out, and is an error where none of the listed ones fits. List the connection that measures it, or leave `function` off the connection when it measures the characteristic another way. A connection taken by name is as before. See [Connections](../fixtures/connections.md).
- **A band takes only `unit` from the fields beside `bands`.** It took `characteristic`, `comparator` and the tolerance too. State them in each band. What stays beside `bands` has to be a limit that can judge, or `unit` alone. A reading can change its verdict. See [Bands](../limits/bands.md).
- **A band of a part file judges only with `low`, `high`, or `nominal` and `accuracy`.** `EQ` or `NE` on a band without `nominal`, such as one with only `low` and `high`, stops the step with an error.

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
| a tolerance without a `nominal` or a `characteristic`, also without a part | add one of the two |

## Pins of readings

In 0.7, a reading with the name of a characteristic got a pin from its name: the `designator` of the characteristic's pin, such as `TP2`, with the fixture connection, instrument and channel at that pin. From 0.8.0, a reading gets these only in a loop over connections or with [`connection=`](../fixtures/use-connections.md). Without either, they are empty. The characteristic and the limit are as before.

The pin is part of what makes readings [one history](../analysis/comparable-results.md), so such a reading starts a new one once: the 0.7 readings have the designator, the 0.8.0 readings have no pin, and Ppk and the charts count them apart. This happens to a reading that 0.7 saved outside a loop, named as a characteristic with a pin, and to each such reading of the [test harness](../reference/python-harness.md). With `connection=` it is saved under the pin's name in the part file, such as `TP_VOUT`, so it joins the old history only where the name and the designator are the same. A loop saved the name already.

## Sequence steps with unittest

From 0.8.0, a step that names a method of a `unittest.TestCase` runs it [as pytest does](../sequences/steps.md#test-target). Before, `setUp` and `setUpClass` didn't run, and the method got pytest fixtures as arguments. Now:

- An argument such as `verify` or `context` is refused before the first step. Take it with an [autouse fixture](../sequences/steps.md#test-target).
- `setUp`, `tearDown` and `setUpClass` run, so code in them that switches equipment now switches it.
- A step can end differently: an error in `setUp` is `errored`, and `@unittest.skip` is `skipped`.

## Time limits

`timeout_seconds` is new in 0.8.0, so no file from 0.7.0 changes its meaning. It [limits what it is written on](../sequences/timeouts.md#time-limit): at the top of a sequence or profile it is the time for the whole sequence, not for each step.

## STDF files

From 0.8.0, [STDF files](../reference/export-formats.md#stdf) have other test numbers, bins and flags. Set up again the programs that read the files. Don't put old and new files into one analysis: the same test has two numbers there, and bin 1 means two different things.

[Characters outside ASCII](../reference/export-formats.md#characters) are written differently: a serial number such as `SN-µ1` was `SN- 1` and is `SN-<U+00B5>1`, and the unit `µV` was `V` and is `uV`. Change what matches these texts, and export the runs again whose files hold such text.

A sweep over numpy integers or `float32` values starts a new history once: older runs hold the text `np.int64(5)` where newer runs hold the number 5.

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
