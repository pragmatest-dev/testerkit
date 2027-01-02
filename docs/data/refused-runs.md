# Refused runs

A refused run is a run that TesterKit can't show in its lists, for example because its file is damaged or could not be written. TesterKit tells you that a run is missing from the list, and keeps what it has of the run: its file, or its events.

This is not the same as a start that is refused: then no test ran, and there is no run. See [Runs](../runs/runs.md).

## Refused run

Each finished run is one file in the [runs store](data-stores.md#runs). TesterKit reads the file to show the run on the [Results screen](../operator-ui/results.md), in `testerkit runs` and in the metrics. A run whose file it refuses, or could not write, is in none of them, so the yield doesn't count it either.

Refusing a run doesn't change or delete its file.

pytest doesn't wait for the file to be written, so it can report that a test passed for a run that is then not saved. Look at the notice in `testerkit runs` or on the Results screen.

## Refusal notice

When runs are refused, `testerkit runs` prints a line for each cause under the list:

```text
1 run in data was written by an older TesterKit (data format 0.1) and is not shown. It is still on disk. See the upgrade notes.
1 run in data was written by a newer TesterKit (data format 0.3) and is not shown. It is still on disk. Upgrade TesterKit on this computer to see it.
1 run file in data is damaged and cannot be opened. It is still on disk. `testerkit runs --refused` lists it.
2 runs in data could not be listed. They are still on disk. `testerkit runs --refused` shows why; `testerkit runs recover` tries them again.
1 run in data could not be saved. `testerkit runs --refused` shows why; `testerkit runs recover` tries it again.
1 run is listed as aborted because its real end could not be saved.
```

`data` is the project's [data directory](data-directory.md). The Results screen shows the same lines above its table, under the heading **N runs are missing from this list**. **Show runs** opens a list of those runs with serial number, project, station, start time and reason. The reason is the cause itself, or **Could not be saved:** with the cause.

`testerkit runs --refused` prints this list with the details of each cause.

## Causes

| Reason in the list | What it means | What to do |
|---|---|---|
| `Older format` | An older TesterKit wrote the file in a format this version doesn't read. | See [Upgrades](../deployment/upgrades.md). |
| `Newer format` | A newer TesterKit wrote the file, for example on another bench. | Upgrade TesterKit on this computer, then [recover it](#recover-refused-runs). |
| `Damaged file` | The content is not a complete run file. | Replace the file with a good copy, if you have one, then [recover it](#recover-refused-runs). |
| `Not listed` | The file could not be read or listed. The detail in `testerkit runs --refused` says why. | Remove the cause, then [recover it](#recover-refused-runs). |
| `Not saved` | The run file could not be written, for example because the disk is full (the reason says so), a value doesn't fit in the file or one of the run's events can't be read. The detail in `testerkit runs --refused` says why. | Remove the cause, or upgrade TesterKit if the cause is in TesterKit, then [recover it](#recover-refused-runs). |

The detail for `Not listed` can be, with the path shortened:

- **`permission denied`, `in use by another program` or `network share or cloud sync unavailable`.** TesterKit first tries for about a minute before it refuses the run. For at least a week after that, it tries again by itself when its [background service](background-services.md) for runs starts. Later, use **Try again**.
- **`run a05bddaa-bfaa is in two files, 2026-12-26/20261226T034119Z_a05bddaa_SN001.parquet and 2026-12-27/20261226T034119Z_a05bddaa_SN001.parquet; remove one copy`.** The same run is there twice, for example because a file was copied by hand. The run is in your list from the first file named. Delete the second one.

## Runs that are not saved

TesterKit writes a run file only when it has all of the run's events. While the service for events reads its event files, for example after an upgrade, a finished run waits and appears a little later. It isn't listed as refused in that time.

A run that is not saved has no file, and is in no list or metric until it is saved. TesterKit writes it from the run's [events](events.md). It tries by itself when its [background service](background-services.md) for runs starts and connects to the one for events, for example after you upgraded TesterKit or restarted the computer and then ran a test.

One case is in both places. A run that was saved as aborted, because TesterKit lost contact with the test, can get its real end later. If that can't be written, the run stays in your lists as aborted and is shown in the list of refused runs, with the reason **Its real end could not be saved** (`End not saved` in `testerkit runs --refused`). It is not counted as missing: the notice has its own line for it, and `recover` and the HTTP API count it apart, as `end_not_saved`.

Right after the service for events starts, it first reads its event files. A run that is tried in that time stays in the list, with that as its reason. Try it again a moment later.

`testerkit data prune` keeps the events of a run that is not saved. A run whose events were deleted by hand can't be saved any more. It leaves the list when you try it again.

Versions before this one did not list such a run. After the upgrade, TesterKit tries to save those runs too, as far as their events still exist.

## Deleting

[Pruning](manage-data.md#pruning) keeps refused runs, so they take disk space. To delete the ones older than 90 days:

```bash
testerkit data prune --store runs --older-than 90d --refused
```

A deleted run also leaves the list.

This deletes run files. A run that was never saved has no file, so `--refused` doesn't delete it. `prune` keeps its events, files and channels and names the two commands: `testerkit runs --refused` lists the runs that could not be saved, and `testerkit runs recover` tries to save them.

## Recover refused runs

After you removed the cause, for example gave yourself permission to read the file, have TesterKit read or save the refused runs again. Click **Recover** under **Show runs** on the Results screen, or use the command:

```bash
testerkit runs recover
```

```text
f631fd74 SN005: now listed
f3cf8156 SN004: file no longer on disk, removed from the list
a05bddaa-bfaa SN001: still not shown: run a05bddaa-bfaa is in two files, 2026-12-26/20261226T034119Z_a05bddaa_SN001.parquet and 2026-12-27/20261226T034119Z_a05bddaa_SN001.parquet; remove one copy
72582698-740a SN002: still not shown: [runs] schema version '0.1': unsupported schema version (known: 0.2)
bea87d45-9a16 SN003: still not shown: [runs] schema version '0.3': unsupported schema version (known: 0.2)
1 now listed, 3 still not shown, 1 no longer on disk.
```

Recovering reads files, and writes the file of a run that is not saved. It doesn't repeat a test. You can use it as often as you like: a run that still can't be listed stays in the list of refused runs with its current reason.

Programs have the same action in the [HTTP API](../reference/http-api.md). An AI assistant can list refused runs with the [MCP tool](../reference/mcp-tools.md) `testerkit_runs`, but the tool doesn't try them again.

## Related pages

- [Upgrades](../deployment/upgrades.md): what a new version does with old data.
- [Results](../operator-ui/results.md): the screen with the notice.
- [Manage data](manage-data.md): copy runs from another bench.
