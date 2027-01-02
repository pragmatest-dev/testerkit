# Storage settings

Storage settings are optional keys in `testerkit.yaml`, the [project file](../reference/project-file.md). They change how TesterKit saves and shows data, for example how many samples of a signal a chart draws.

You don't need any of them to start: each has a [default](#defaults). To choose the folder where data is saved, see [Data directory](data-directory.md).

## Example setting

A test recorded 3000 samples of a supply rail in the [channel](channels.md) `rail.soak`, a named signal over time. This setting limits what a chart draws:

```yaml
# testerkit.yaml
name: power-board
data_dir: data
channels:
  display_max_points: 500
```

With the default, the channel's page in the [operator UI](../operator-ui/channels.md) draws all 3000 samples. With this setting it draws 269, and says why:

```text
Every sample up to 500 rows; above that, M4-reduced (first/last/min/max per pixel column), so spikes are kept.
```

M4 is the method that picks the samples. It divides the time into 125 columns here and keeps the first, last, lowest and highest sample of each. One sample is often two of these, so fewer than 500 remain.

A single high reading in the middle of the signal is still in the reduced chart. The saved data keeps all samples.

The settings are in the blocks `channels`, `files`, `session` and `stream`. A misspelled key stops `pytest` before the first test, and `testerkit validate` reports it too:

```text
ERROR: testerkit.yaml: channels.display_points: Extra inputs are not permitted
```

## Channel settings

`channels.display_max_points` is the most samples a chart draws before it is reduced. It also applies to the table under a channel's chart, and to the waveform charts of a run. Lower it if a page loads or draws slowly. Raise it if you want to see every sample of a longer signal. A running `testerkit serve` uses the new value when you reload the page.

The other keys set how samples are collected before they are written or sent to a live chart. A longer wait gives fewer, larger writes, and the samples appear later:

| Keys | What they set |
|---|---|
| `writer_flush_threshold`, `writer_flush_interval_seconds` | how many samples, or how many seconds, before a write to disk |
| `sink_flush_rows`, `sink_flush_interval_seconds` | how many samples, or how many seconds, `testerkit.channels.stream` collects |
| `push_max_rows`, `push_max_wait_seconds`, `push_queue_max` | the same for live charts, and how many samples wait before the oldest are left out of the live chart |

These keys work in tests started with `pytest` and in scripts that connect to a station with [`testerkit.connect`](../reference/python-connect.md).

## File settings

`files.backend` is the address of another place for [attached files](files.md), such as photos: a folder like `file:///mnt/lab/captures`, or an address that starts with `s3://`. The files are then no longer in the [data directory](data-directory.md). The environment variable `TESTERKIT_FILES_BACKEND` wins over it. A `pytest --data-dir` run that names another data directory saves its `run_config.yaml` and `packages.json` there.

The list of files and `testerkit forward` search the current place, including files saved while no service was running. The first saved file makes the folder. If a folder in which files were found before is not there, such as a share that isn't mounted, both say so with its address. `testerkit forward` then still sends the runs and the other data, and `--once` ends with an error.

If a share was mounted late, files that were saved on it before can be missing. This checks it in full: `testerkit data index build --rebuild --store files` for the list, and `testerkit forward --once --full-check` for the upload. The second looks through every date folder and sends what was not sent before.

TesterKit looks for files only in the current place. Files saved before a change stay where they are, and their links stop working until you set the old place again or move the files.

## Session settings

A [session](sessions.md) is the period from when a program starts using TesterKit until it finishes. If the program dies, TesterKit closes the session for it. On the same computer it does so when no process of the session is alive, and these settings are not used. An unfinished run is ended separately: see [Crash behavior](data-stores.md#crash-behavior).

They are used when TesterKit can't check the processes, for example because they ran on another computer. The session is then closed after it has recorded nothing for `session.idle_lease_seconds` plus `session.abandon_grace_seconds`. Raise the first if a test can be quiet for longer. It can't be less than 900. A connection made with `testerkit.connect` uses at least one hour. `session.abandon_reason` is the text saved with the closed session.

A long recording has to show that it is still going. `stream.checkpoint_interval_seconds` is the number of seconds between these signs. It must be less than `idle_lease_seconds`. `testerkit validate` doesn't find a value that is too large: `pytest` stops with an `INTERNALERROR` that ends in this line:

```text
ValueError: checkpoint_interval_seconds (1000.0s) must be < idle_lease_seconds (900.0s) so a live stream asserts within the lease
```

## Defaults

| Setting | Default |
|---|---|
| `channels.display_max_points` | 20000 samples |
| `channels.writer_flush_threshold`, `writer_flush_interval_seconds` | 100 samples, 1 second |
| `channels.sink_flush_rows`, `sink_flush_interval_seconds` | 1000 samples, 0.005 seconds |
| `channels.push_max_rows`, `push_max_wait_seconds`, `push_queue_max` | 1000 samples, 0.05 seconds, 10000 samples |
| `files.backend` | the folder `files` in the data directory |
| `session.idle_lease_seconds` | 900 seconds |
| `session.abandon_grace_seconds` | 300 seconds |
| `session.abandon_reason` | `abandoned` |
| `stream.checkpoint_interval_seconds` | a third of `session.idle_lease_seconds` |

## Related pages

- [Project file](../reference/project-file.md): every key of `testerkit.yaml`.
- [Performance limits](../reference/performance-limits.md): how much data TesterKit can record.
