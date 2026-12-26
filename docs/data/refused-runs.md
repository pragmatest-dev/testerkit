# Refused runs

A refused run is a saved run that TesterKit can't add to its lists, for example because its file is damaged. The file stays on disk, and TesterKit tells you that a run is missing from the list.

This is not the same as a start that is refused: then no test ran, and there is no run. See [Runs](../runs/runs.md).

## Refused run

Each finished run is one file in the [runs store](data-stores.md#runs). TesterKit reads the file to show the run on the [Results screen](../operator-ui/results.md), in `testerkit runs` and in the metrics. A run whose file it refuses is in none of them, so the yield doesn't count it either.

Refusing a run doesn't change or delete its file.

## Refusal notice

When runs are refused, `testerkit runs` prints a line for each cause under the list:

```text
1 run in data was written by an older TesterKit (data format 0.1) and is not shown. They are still on disk. See the upgrade notes.
1 run in data was written by a newer TesterKit (data format 0.3) and is not shown. They are still on disk. Upgrade TesterKit on this computer to see them.
1 run file in data is damaged and cannot be opened. They are still on disk. `testerkit runs --refused` lists them.
2 runs in data could not be added to the results list. They are still on disk. `testerkit runs --refused` shows why; `testerkit runs add-again` tries them again.
```

`data` is the project's [data directory](data-directory.md). The Results screen shows the same lines above its table. **Show runs** opens a list of the refused runs with serial number, project, hostname, start time and reason.

`testerkit runs --refused` prints this list with the details of each cause.

## Causes

| Reason in the list | What it means | What to do |
|---|---|---|
| `Older format` | An older TesterKit wrote the file in a format this version doesn't read. | See [Upgrades](../deployment/upgrades.md). |
| `Newer format` | A newer TesterKit wrote the file, for example on another bench. | Upgrade TesterKit on this computer, then [add the run again](#adding-again). |
| `Damaged file` | The content is not a complete run file. | Replace the file with a good copy, if you have one, then [add the run again](#adding-again). |
| `Not added` | The file could not be read or added. The detail in `testerkit runs --refused` says why. | Remove the cause, then [add the run again](#adding-again). |

The detail for `Not added` can be, with the path shortened:

- **`permission denied`, `in use by another program` or `network share or cloud sync unavailable`.** TesterKit first tries for about a minute before it refuses the run. For at least a week after that, it tries again by itself when its [background service](background-services.md) for runs starts. Later, use **Try adding again**.
- **`run a05bddaa-bfaa is already stored from 2026-12-26/20261226T034119Z_a05bddaa_SN001.parquet; remove one copy`.** The same run is there twice, for example because a file was copied by hand. The run is in your list from the other file. Delete the copy that is not in the list. The message names the one that is.

## Adding again

After you removed the cause, for example gave yourself permission to read the file, have TesterKit read the refused files again. Click **Try adding again** under **Show runs** on the Results screen, or use the command:

```bash
testerkit runs add-again
```

```text
f631fd74 SN005: now listed
f3cf8156 SN004: file no longer on disk, removed from the list
a05bddaa-bfaa SN001: still not shown: run a05bddaa-bfaa is already stored from 2026-12-26/20261226T034119Z_a05bddaa_SN001.parquet; remove one copy
72582698-740a SN002: still not shown: [runs] schema version '0.1': unsupported schema version (known: 0.2)
bea87d45-9a16 SN003: still not shown: [runs] schema version '0.3': unsupported schema version (known: 0.2)
1 added, 3 still not shown, 1 no longer on disk.
```

"Try adding again" reads files. It doesn't repeat a test. You can use it as often as you like: a run that still can't be added stays in the list of refused runs with its current reason.

Agents and programs have the same action in the [MCP tool](../reference/mcp-tools.md) `testerkit_runs` and the [HTTP API](../reference/http-api.md).

## Related pages

- [Upgrades](../deployment/upgrades.md): what a new version does with old data.
- [Results](../operator-ui/results.md): the screen with the notice.
- [Manage data](manage-data.md): copy runs from another bench.
