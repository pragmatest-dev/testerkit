# Manage data

This page shows how to back up, merge, move and delete saved data. You need to know which folder your project uses: see [Data directory](data-directory.md). In the output, paths are shortened and some lines left out.

## Backup

Copy the whole data directory while no test is running:

```bash
cp -r data ../backup-2026-12-25
```

To restore the copy, import it into the data directory of a project:

```bash
testerkit data import ../backup-2026-12-25
testerkit runs
```

The restored runs are in the list.

If [`files.backend`](storage-settings.md#file-settings) is set, the attached files are in that folder. Copy it too, and copy it back yourself: the import doesn't include it.

## Merge

`testerkit data import` adds the data of another folder, for example from a second bench, to the current one:

```bash
testerkit data import ../otherbench/data
```

```text
Merged 56 file(s) from otherbench/data into my-project/data.
18 file(s) already in my-project/data differ from the source's copy and were not overwritten:
  my-project/data/runs/_epochs.json
  ...
Store services restarted; warm indexes rebuild on next access.
```

Nothing is overwritten, and the source stays as it is. The list can name files that begin with `_`. They are not test data, and you can ignore them. For any other file, the two folders have different content under one name, and yours was kept. To compare a run, open it from each folder with `testerkit show <run ID> --data-dir <folder>`. The list stops after ten files. You can repeat the command: data that is already there is skipped.

## Promotion

A project that keeps its data in its own folder can change to the shared folder of the computer:

```bash
testerkit data promote --dry-run
testerkit data promote
```

```text
Found 1 run parquets total.
  1 to promote
  2 event file(s), 0 channel segment(s), 2 stored file(s) to carry

Copied 1 run parquet(s) + 2 event file(s) + 0 channel segment(s) + 2 stored file(s) to testerkit/data/
Updated testerkit.yaml: removed `data_dir` override.
```

The next run is saved in the shared folder. Runs made with the example files of `testerkit init` are left out unless you add `--include-starter`. So is a channel or event file that a program is still writing; `promote` says how many, and why. The old folder is not deleted. Check `testerkit runs` before you delete it yourself: runs that were left out exist only there.

## Pruning

`testerkit data prune` deletes data older than a number of days. **It can't be undone**, so start with `--dry-run`:

```bash
testerkit data prune --older-than 90d --store runs --dry-run
```

```text
[dry-run] Removed runs/20261226T034010Z_ccd21fef_SN001.parquet
[dry-run] Removed runs/20261226T034116Z_e8da229f_SN002.parquet

2 items would be removed.
```

Without `--dry-run`, the data is deleted. `--store` is required:

| `--store` | What is deleted |
|---|---|
| `runs` | old runs |
| `files` | old files that no saved run links to. A run's [configuration](run-configuration.md) and [package list](trace-a-unit.md#environment) are kept as long as the run |
| `channels` | old channels that no saved run links to |
| `events` | old events that were sent to a TesterKit server, which collects the data of several computers. Events of a run that has no saved run file are kept |
| `all` | all of these |

A [prompt's picture](files.md#files-kept-once) is never deleted, whatever its age. A part file that a stopped save of such a picture left is deleted once it is a day old, whatever `--older-than` says. Other part files age out like any other file.

A channel file that a program can still add to is kept, whatever its age; `prune` says that it is still being written. One whose program ended without closing it ages out like any other.

Files and channels go first and runs last. What only the deleted runs linked to is therefore deleted the next time you prune. If a run file can't be read, files and channels are kept. If a run folder can't be read, a link in the runs folder leads nowhere, or `runs` or a date folder is a link to an empty folder, as with a disk that isn't connected, the command stops and deletes nothing.

A run that started and has no saved run file, such as one whose file [could not be written](refused-runs.md), has only its events. `prune` keeps the event files that hold them, also when they were sent, and deletes the other event files of that day. The files and channels of that run's session are kept too, and the files of other sessions that its events link to. Where an event file cannot be read, for example because it is damaged, the files and channels of its session are kept, because the events may belong to such a run. `prune` then names the commands that [list such runs and try to save them](refused-runs.md):

```text
Kept 1 event folder(s) older than 90d: they are from a run that has no saved run file.
```

Runs that this version can't show, the [refused runs](refused-runs.md), are kept. The command counts them for each reason and names the two commands:

```text
Kept 12 runs older than 90d that this version can't show (older format).
To see them: testerkit runs --refused
To delete them: testerkit data prune --store runs --older-than 90d --refused
```

`--refused` deletes the refused runs older than the number of days, and no other run. It works with `--store runs` only, also with `--dry-run`.

`testerkit forward` sends every run, also the runs saved through the [results client](../integrations/results-client.md). TesterKit 0.7 did not send those, and `prune` on such a computer always kept them: the first `forward` after an upgrade sends the ones already saved, and `prune` then deletes the old ones like any other run. It can't be undone.

On a computer that sends its data to a server with `testerkit forward`, runs, files, channels and events are deleted only when `forward` has noted that it sent them. The exception are files and channels that every `forward` leaves out, see below. A run is deleted only when it is known to have arrived, also with `--refused`. Events that were never sent are kept, also on a computer that uses no server. The command says how many it kept and why:

```text
Kept 4 file(s) older than 90d: `testerkit forward` has not sent them.
Kept 1 channel file(s) older than 90d: `testerkit forward` has not sent them.
Kept 1 event folder(s) older than 90d: they hold events that `testerkit forward` has not sent.
```

A computer that never ran `forward` deletes runs, files and channels by age. A computer that ran it counts as sending, also when no upload got through.

Files that every `forward` leaves out with `--no-files`, and channels with `--no-channels`, are deleted by age. Once one `forward` without the option has run, for example in a second scheduled task, they are deleted only when sent. A computer that has sent files or channels once keeps the unsent ones, also after every `forward` leaves them out. Where a second task sends them, run it once before the first `prune`: until then they are deleted by age.

Also kept are a file that the server refused, a channel file that can't be read to its end, and a recording that was not finished. So is a channel file that could not be read when its turn came and that the server did not take later. `prune` names these with a reason of their own, and `testerkit forward --once --full-check` tries them again. All channels are kept if `channels/_forward_passed_over.json`, `forward`'s notes on what did not arrive, is missing or can't be read.

What `forward --no-cursor` sends is not noted, so `prune` keeps it. `testerkit forward --once --full-check` sends what is not noted and notes it. After an upgrade from an earlier version, channels that it sent can be kept until one `forward` has run: that one reads every date folder and notes what the server has.

If `forward` can't read an event file, it sends what it can and keeps the folder. After you repair the file, `forward` sends it again, and clears it on a later pass in which the file has not changed. With `--once`, run it twice.

When you copy an event file into the data directory, copy it under a temporary name, such as one that ends in `.part`, and rename it when the copy is complete. A copy under the real name that pauses for longer than one `forward` pass can be cleared before all of it has arrived.

Pruning works on a folder inside the project or named by its `data_dir`. For the shared folder it stops with `Refusing to prune`. To prune it, run the command in a project whose `data_dir` is the path of the shared folder. This deletes old runs of every project that uses it.

There is no command to delete a single run.

## Index rebuild

An index is a file TesterKit builds from the data to search it fast. If a list looks wrong, for example after you copied files by hand, rebuild it. To add runs from another folder, use [`testerkit data import`](#merge) instead. TesterKit rebuilds the indexes of runs, events and channels itself when their folder has another path than before, as after a move or a copy, so a folder that two mounts reach under different paths is rebuilt at each switch.

```bash
testerkit data reindex
```

```text
Index services stopped. Index will rebuild on next query.
```

This doesn't change your data. The next command that reads it takes longer.

An index that is being built answers nothing until it has read every file, so a list never comes back with a part of the data. This also holds after `testerkit data index build --rebuild`, and for the new index that an [upgrade](../deployment/upgrades.md) makes.

The same holds for the files on disk when a service starts again: it answers once it has read those written while it didn't run. A run that had no run file yet is saved afterwards, from its events, and can be missing from the first answers.

A test run does not wait: it takes answers to its [prompts](../runs/answer-a-prompt.md) and follows new events while an index is built. A file that an index can't read is left out, and the service's log names it.

| What asks | While the index is built |
|---|---|
| A command | waits, and shows on the error output the files read, the total and the seconds. `--json` output stays clean. |
| Python | waits, and gives one warning. |
| The HTTP API | waits up to 10 seconds, then answers `503` with `Retry-After` and both counts. |
| The MCP tools | wait up to 10 seconds, then answer with an error that has both counts. |
| The operator UI | does not wait: lists show what has been read, with a notice in the header. The page of a run or a channel that is not read yet says so, with both counts, and loads again when the index is built. |

A command and Python give up after 60 seconds in which no further file was read, or when the service stops. A command then ends with exit code 1, and Python raises `IndexNotReadyError`, with the files read and the total as `files_read` and `files_total`. Neither limits the whole wait, so a large store can finish. The data is not affected. If the count does not move, run `testerkit service stop` with the store's name, such as `testerkit service stop runs`: the service starts again and goes on.

A program that must not wait can ask first. `index_built()` is on `RunsQuery` and `EventStore`, and `testerkit.channels.index_built()` and `testerkit.files.index_built()` answer for the other two stores.

## Related pages

- [Background services](background-services.md): the programs that keep the indexes.
- [Upgrades](../deployment/upgrades.md): what happens to old data in a new version.
- [Refused runs](refused-runs.md): runs that this version can't read.
