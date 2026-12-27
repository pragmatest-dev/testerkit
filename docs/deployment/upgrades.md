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
Restarting RunsDuckDBManager daemon (running instance is incompatible with this client)
Reading the run files into a new index...
No test runs found.
1 run in data was written by an older TesterKit (data format 0.1) and is not shown. They are still on disk. See the upgrade notes.
```

The first two lines are normal after an upgrade: TesterKit restarts the background service that lists the runs. "The upgrade notes" are this page.

These are refused runs: runs that this version can't show. `testerkit runs --refused` lists them with their serial numbers. They are missing from the metrics too, and [adding them again](../data/refused-runs.md#adding-again) doesn't help. **No command converts them.** To look at them, install the old version in a virtual environment of its own, and use it in the project folder:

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
stations/starter_station.yaml FAIL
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

**Do not rename a maximum or minimum to `nominal`.** A nominal value alone judges nothing. A limit with `LE`, `LT`, `GE`, `GT` or `EQ` on such a band stops the step with an error.

Check your limits too: a limit that only names a characteristic passed exactly the `value` before. With only `nominal` or `typical` in the band, the reading is now [not judged](../limits/limits.md#unjudged-readings). Instrument files don't change.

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
