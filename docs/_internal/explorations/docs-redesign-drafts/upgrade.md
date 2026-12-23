# Upgrade TesterKit

What changes when you install a newer version, and what happens to the results you already have.

TesterKit is not at version 1.0 yet, so a new version can change how files are written and how results are stored. Don't upgrade a production bench on the morning you need it.

## Your old results

Upgrading never changes or deletes a result file. But a version reads only its own data format. If the format changed, older runs disappear from the lists, and TesterKit tells you so:

```text
2 runs in data were written by an older TesterKit (data format 0.1) and are not shown.
They are still on disk. See the upgrade notes.
```

This page is those notes.

| Written by | Data format | Shown by 0.7 |
|---|---|---|
| 0.7 | 0.2 | Yes |
| 0.6 and older | 0.1 or none | No |

**There is no converter.** To look at old runs, keep the old version beside the new one. This was tried with 0.6.0 and today's version on one data folder: each lists its own runs and leaves the other's alone.

```bash
python3.12 -m venv old-testerkit
old-testerkit/bin/pip install "testerkit==0.6.0" "filelock<3.21"
old-testerkit/bin/testerkit runs
```

0.6.0 needs the older `filelock` named there. Without it, it no longer starts.

If you must keep results for years, export the runs that matter to a format that doesn't depend on TesterKit, [CSV, JSON or a report](../analyze-results/export-results.md#what-each-format-leaves-out), before you upgrade.

> **Don't prune straight after an upgrade.** [Prune](keep-move-and-clean-up-data.md#free-some-space) deletes old-format runs by age, although the lists no longer show them.

## Upgrade a bench

1. **Read the [changelog](https://github.com/pragmatest-dev/testerkit/blob/main/CHANGELOG.md)** for every version between yours and the new one. Look for "Breaking".
2. **[Back up the data folder](keep-move-and-clean-up-data.md#back-up),** and commit your project.
3. **Note what you have now,** so you can go back:

   ```bash
   testerkit --version
   pip freeze > before-upgrade.txt
   ```

4. **Wait until no run is going,** and stop `testerkit serve`.
5. **Install a version you name.** That way every bench gets the same one:

   ```bash
   pip install "testerkit==0.7.2"
   ```

6. **Check your files.** Then run once with no hardware, and once with a unit you know is good:

   ```bash
   testerkit validate
   testerkit schema refresh
   pytest --mock-instruments
   ```

   `validate` names each line the new version doesn't accept and how to fix it. `schema refresh` updates the help your editor shows in YAML files.
7. **Do one bench first.** Let it run for a few days, then do the others.

The first list after an upgrade can take a while: TesterKit reads your result files again. It says `Reading the run files into a new index...`.

## Go back

```bash
pip install -r before-upgrade.txt
```

Go back to the old commit of your project too, if you changed files for the new version. Runs made in between are still on disk. If the format changed, the old version doesn't list them; you'll see them again after the next upgrade.

## Good to know

- **Benches and a TesterKit server go together.** Live updates between 0.7 and anything older stop until both are upgraded. Finished runs are a separate upload.
- **Two versions can share one data folder,** but each restarts the background services when you switch. Don't switch during a run.
- **`testerkit runs --refused`** lists every run that isn't shown, with the reason. `testerkit runs add-again` tries them once more. It can't bring back an older format.
