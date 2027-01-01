# Data stores

TesterKit saves what your tests produce in stores: runs, events, channels and files. A store is a folder in the project's [data directory](data-directory.md) that holds one kind of data. A test of a 5 V supply, for example, puts its verdict in the runs store and a photo of the board in the files store.

You don't choose a store. TesterKit picks it from what you record, as the table under [Store contents](#store-contents) shows.

## Store contents

The [`10-artifacts-and-byte-streams` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/10-artifacts-and-byte-streams) runs one test with a class that stands in for the power supply. The test takes a photo, writes a log while it reads the supply, and checks the average voltage. After one run, the data directory holds:

```text
data/
├── runs/2026-12-26/             one file: the finished run
├── events/2026-12-26/           what happened, in order
├── channels/2026-12-26/         psu.voltage and psu.current
└── files/2026-12-26/<session>/  uut_photo.png, burn_log.jsonl and the other files
```

Data is filed by date, in UTC. `<session>` is the ID of the [session](sessions.md). Names that begin with `_` are left out here: they belong to TesterKit.

| What you record | Store |
|---|---|
| a measurement, with `verify` or `measure` | runs |
| a number or a text, with `observe` | runs |
| a waveform, a list or a dictionary, with `observe` | channels, with a link in the run |
| an image or another object, with `observe` | files, with a link in the run |
| samples, with `stream` | channels |
| a reading from an instrument of the [station](../stations/stations.md) | channels |
| a file that grows during the test, with `testerkit.files.stream` | files |

`verify`, `measure`, `observe` and `stream` are the [functions a test records with](../reference/python-verbs.md).

## Runs

The runs store has one file for each finished [run](../runs/runs.md). The file holds the steps, the measurements with their limits, and the conditions. It is a Parquet file, a table format that data tools can read. [Run file](../reference/run-file.md) lists its fields.

The file is written when the run ends. Until then, the [Results screen](../operator-ui/results.md) shows the run from its events.

## Events

An [event](events.md) is one entry in the record of what happened, such as the start of a step or a measurement. The run file is made from the events of the run.

## Channels

A [channel](channels.md) is a named signal over time, such as `psu.voltage`. Each sample has a time and a value. The samples are kept in this store only: the events say when a channel started and ended.

## Files

The files store keeps each [attached file](files.md) in its own format: the photo is a PNG file that any image viewer opens. The run holds a link that starts with `file://`.

## Crash behavior

This is what remains when the `pytest` process is killed in the middle of a test:

| Data | After the crash |
|---|---|
| the run, the start of each step, and `failed` and `errored` readings | kept |
| other measurements and events | kept, except the last ones, from about one second, which were not on disk yet |
| channel samples | kept, except the last ones, which were not on disk yet |
| a file the test attached | kept |
| a `.jsonl` or raw file that was still growing | on disk up to its last write, but not listed on the Files screen |

The run file doesn't exist yet at that moment, and the run is shown as running. TesterKit later ends the run with the outcome `aborted` and writes its file from the events, with the measurements taken before the crash. TesterKit usually does this within seconds, because its [background service](background-services.md) for runs notices that the process is gone.

If that service has ended too, for example because the computer was switched off, start `testerkit serve`: the run appears and is ended. It takes a little over 15 minutes from the run's last event if another program has the number of the run's process by then, or if the run was on another computer.

## Related pages

- [Events](events.md): what the record of a run contains.
- [Channels](channels.md): how signals are named and stored.
- [Files](files.md): attach a photo, a log or a report.
- [Data directory](data-directory.md): where the stores are, and how to move them.
