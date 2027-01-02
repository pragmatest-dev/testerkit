# Files

The Files screen lists the files that tests saved, such as pictures, logs and instrument data files, and previews them. Open it at `/files`.

![The Files table with a report, a log, an instrument data file, a picture and a run configuration, each with its type, size, time and a Download link](../_assets/operator-ui/files.png)

## Contents

Each row has the **Filename**, **Type**, **Size** and time **Created**, newest first. `run_config.yaml` and `packages.json` are written by TesterKit: they are the [configuration the run used](../data/run-configuration.md) and the [packages it used](../data/trace-a-unit.md#environment). A file named by a long run of letters and digits is [kept once](../data/files.md#files-kept-once), such as a prompt's picture; it has no session.

**Live** says **● live** for a file that is still being written with `testerkit.files.stream`, also one that was started before you opened the screen, **○ done** for a saved file, and **not closed** for one whose session ended while it was being written, such as when the program was killed. A **not closed** row has no size and no link.

The screen reads the newest 1000 files and lists up to 200 of those that match the filters.

## Actions

- Click a filename to open its page, with the session that wrote it and a preview. Pictures, videos, JSON, JSONL, CSV, text, `.npy` and `.npz` files have one.
- Click **Download** to save the file. Use it for other types, such as `.bin`, and for files over 2 MB, which have no preview.
- Click **Refresh** to read the list again.

## Filters

**Type**, **Filename contains**, **Since (ISO)** and **Until (ISO)** narrow the list. Rows of **● live** and **not closed** files are filtered too, by the session, type, name and the time they were started. Write a time as `2026-12-25T22:57:30`, in the time zone of the computer that runs `testerkit serve`. **Created** is in the time zone of your browser. The filters are kept in the address, for example `/files?name=burn`.

## Empty state

"No artifact files yet." or "FileStore directory not found." means that nothing is saved, not even the `run_config.yaml` of a run. "No files match the current filters." means that there are files, and the filters leave all of them out.

## Related pages

- [Files](../data/files.md): how files are stored and linked to a measurement.
- [Attach a file](../tests/attach-a-file.md): save one from a test.
- [Command line](../reference/cli.md): `testerkit files` prints the same list.
