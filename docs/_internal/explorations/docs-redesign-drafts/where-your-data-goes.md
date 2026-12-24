# Where your data goes

TesterKit saves every run to files on this computer. No server or database is needed. This page says where they are, what survives when something goes wrong, and how to clear them.

> **Draft note, remove before publishing.** Checked on main `e48fa091`, run 2026-12-23. Outputs are trimmed to the lines that matter. The disk-full and power-loss rows were tried on `87c5dabd`, on Linux, and not again.

## Find the folder

pytest prints it on the second line of every run:

```text
testerkit: results → data
```

TesterKit uses the first of these that is set:

| Order | Where it's set | Use it for |
|---|---|---|
| 1 | `--data-dir` on the command line | one run |
| 2 | `data_dir:` in `testerkit.yaml` | keeping a project's results in the project |
| 3 | `TESTERKIT_HOME` environment variable (the folder `data` in it) | a whole computer |
| 4 | nothing: your user's data folder, `~/.local/share/testerkit/data` on Linux | |

Projects without a `data_dir` share the folder in your user account, so `testerkit runs` lists all of them together. A project made with `testerkit init` starts with `data_dir: data`, its own folder.

## What's in it

| Folder | Holds | Format |
|---|---|---|
| `runs/` | One file for each finished run, with its steps, readings and limits | Parquet |
| `channels/` | Readings over time, such as waveforms and soak logs | Arrow |
| `files/` | Pictures and other files your tests saved | as saved |
| `events/` | Everything that happened, in order | Arrow |

Inside each, files are sorted into one folder per day:

```text
data/runs/runs/2026-12-24/20261224T004536Z_aed65d9c_PB-0001.parquet
```

The name holds the start time, the first 8 characters of the run's ID and the serial number. Runs sent in from [another program](../get-started/coming-from-teststand-openhtf-opentap.md#keep-your-old-tests-running) are in `data/runs/2026-12-23/`, without the second `runs`.

[Parquet](https://parquet.apache.org/) is an open format that Python, MATLAB and most data tools can read, so your results aren't locked in. To read them from TesterKit, use the operator UI, `testerkit show` or `testerkit export`.

Files starting with `_` are TesterKit's index. It's rebuilt from the other files when needed.

## Times

- **Folder and file names use UTC,** which is what the `Z` in the name means. An evening run can be in tomorrow's folder.
- **Screens and `testerkit show` use local time.** Add `--utc` to `show` for UTC.
- **All times come from this computer's clock.** TesterKit doesn't check it. If it's wrong, the run is saved with the wrong time and sorted by it, and can't be corrected later. Keep the bench computer's clock set automatically.
- **If the computer runs on UTC but the bench doesn't,** set `timezone: Europe/Berlin` in the [station file](../set-up-the-bench/stations.md). It decides which day a run counts for.

## When something goes wrong

| What happens | What you have afterwards |
|---|---|
| A test raises an error | The run is saved as [errored](outcomes.md), with every reading |
| pytest is killed | After about a minute the run shows as **aborted**. The steps that finished are there. The step that was running says **aborted** too, and keeps the readings it had taken. Later steps show as `never_ran`. |
| pytest itself crashes, for example in a hook in `conftest.py` | The run is saved as **errored**, with what had been measured. The steps that didn't start give the reason, `pytest crashed: …` |
| pytest is killed before the first step or fixture starts | No run, because nothing was tested |
| The computer loses power | The run is missing until the next test starts on this bench. Then it shows as **RUNNING**, and turns to **aborted** about 15 minutes after its last reading. If the power goes in the first moments, there is nothing. |
| The disk is full before the start | No test runs. It takes about half a minute, then pytest stops with `INTERNALERROR` |
| The disk fills up during the run | pytest stops with `INTERNALERROR … No space left on device`. **The run is not in the list,** whatever it had measured. |

After any of these, test the unit again.

If the disk was full, free some space and start the run again.

## Back up or move

Don't just copy the folder: some files in it belong to this PC only, and importing such a copy can end an unrelated program on the other one. [Keep, move and clean up your data](../run-and-operate/keep-move-and-clean-up-data.md#back-up) has the command that leaves them out. To add a copy made that way to this computer's results:

```bash
testerkit data import /path/to/other/data
```

Runs you already have are skipped. Do it when no test is running on either computer.

## Clear old results

There is no way to edit or delete one run. A record you could change isn't evidence. If a unit was tested by mistake, test it again; both runs stay.

You can clear by age, if the project has a `data_dir` of its own. On the shared folder TesterKit refuses, because other projects use it too. Look first:

```bash
testerkit data prune --store all --older-than 90d --dry-run
```

Then run it without `--dry-run`. Deleted data is gone.

Trial runs can't be cleared separately, only by age. To keep them out of the real results:

- run them in the `development` [phase](phases.md)
- or give them their own folder: `pytest --data-dir trial`. Delete that folder when you're done.

## Good to know

- **Don't commit the data folder to git.** `testerkit init` puts it in `.gitignore`.
- **Don't delete single files by hand.** Lists, and files that belong to the same run, would no longer match. If one run must leave the list, [move its file out](../run-and-operate/keep-move-and-clean-up-data.md#good-to-know).
- **`data_dir` beats `TESTERKIT_HOME`.** A project that names its own folder ignores the variable.

## Open

- WAITS: Y229 (issue 42). Once the first step or fixture has started there will always be a run. Today a run killed in its first second can leave nothing.
- OPEN: Issues 60 and 130, and a new finding about the disk filling up, would change the table in "When something goes wrong" too. Power loss was tested by killing every TesterKit process at once, not by switching a computer off.
- WAITS: shared store by default (adopted 2026-12-22). It changes "Find the folder", and the sentence about `testerkit init`.

## Next

Every path and format is in the [data reference](../reference/data/parquet-schema.md).
