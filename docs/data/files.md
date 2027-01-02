# Files

A file in TesterKit is data saved during a test in a format of its own, such as a photo of the board or a capture file from a scope. TesterKit keeps a copy in the files store, one of the [data stores](data-stores.md), and the run holds a link to it.

You don't need this for numbers, texts and waveforms: those are saved in the other stores.

## File

The [`10-artifacts-and-byte-streams` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/10-artifacts-and-byte-streams) saves files in one test. A class in the example stands in for the power supply.

```python
# tests/test_burn_in.py (excerpt)
def test_uut_burn_in(observe, verify, psu) -> None:
    observe("uut_photo", snapshot_uut(serial="SN-DEMO-001"))
    observe("vendor_capture", vendor_blob)

    with testerkit.files.stream("burn_log", format="jsonl") as log:
        observe("burn_log", log)
        log.write({"event": "psu_on", "voltage_set": 5.0})

    observe("burn_report", report)
```

`observe` is a [pytest fixture](https://docs.pytest.org/en/stable/explanation/fixtures.html#what-fixtures-are) from TesterKit that records a named value. `snapshot_uut` is a function of the example that draws a picture of the unit. `vendor_blob` holds bytes, and `report` is a [Pydantic](https://docs.pydantic.dev/latest/concepts/models/) model, an object with named fields. The example creates both in the lines left out here. `testerkit.files.stream` opens a file that grows during the test.

After the run, the files store holds:

```text
data/files/2026-12-26/<session>/
├── uut_photo.png
├── vendor_capture.bin
├── burn_log.jsonl
├── burn_report.json
├── packages.json
└── run_config.yaml
```

`<session>` is the ID of the [session](sessions.md). TesterKit adds two files to each `pytest` run: `run_config.yaml`, the [run configuration](run-configuration.md), and `packages.json`, the [packages the run used](trace-a-unit.md#environment).

Beside each file is a second one whose name ends in `.meta.json`. It records the type and the size of the file. [File records](../reference/files-schema.md) lists its fields.

## Files kept once

The picture of a [prompt](../tests/prompts.md#pictures) is the same in every run, so TesterKit keeps one copy in each data folder, named after its contents (its SHA-256). Its ending says what it is: `.png`, `.jpg`, `.gif` or `.webp`.

```text
data/files/_content/9f86d081…0a08.png
```

Its link is `file://_content/<name>`, which the prompt's event holds. The same picture saved again adds nothing. It belongs to no session, and [`testerkit forward`](../reference/cli.md#testerkit-forward) sends it once.

[Pruning](manage-data.md#pruning) never deletes it, also when no run uses it any more, or when a run stopped before it asked the question. Only the event names the picture: once [pruning](manage-data.md#pruning) has removed the events of an old run, the run's page no longer lists its pictures, although the files are still there. A save of one that was stopped can leave a part file, which pruning removes after a day.

## File formats

The type of the value decides the form of the file:

| Value you give to `observe` | Saved as |
|---|---|
| an image from the Pillow library | `.png` |
| `bytes` | `.bin` |
| a Pydantic model | `.json` |
| `XYData`, TesterKit's type for a curve | `.npz`, the NumPy archive format |
| a pandas table | `.parquet` |
| a `Path` to a file on disk | a copy with the same ending, such as `.tdms` |

A curve has its own x values, such as current against voltage. A waveform is sampled over time and goes to a [channel](channels.md).

Another kind of object is saved with Python's `pickle`, as `.pkl`, and the test gives a warning that names the type. Only Python can read such a file. You can [give the type a form of its own](../integrations/extension-points.md).

The file gets the name you gave plus the ending, with `_` for a character that isn't possible in a file name and a very long name cut. A saved file is not overwritten: when a session saves `shot` twice, it has `shot.bin` and `shot_2.bin`. The same happens when [`files.backend`](storage-settings.md#file-settings) puts files in another place.

## Links from readings

`observe` saves the link as an output of the step that recorded it, or of the [vector](data-model.md#vector), one set of conditions the step ran under. The link has the date, the session and the name of the file:

```text
uut_photo=file://2026-12-26/e0319f97-9c22-4588-824d-400972bba309/uut_photo.png
```

It is not a path on your disk. The file is at that address inside the `files` folder of the [data directory](data-directory.md), so the link stays valid when the whole data directory moves.

When a step observes two files under one name, its output links the last one, and TesterKit gives a warning. The earlier file has no link, and pruning can delete it. Give each file its own name.

A file saved with `testerkit.files.stream` alone, or with `testerkit.files.write`, which saves a finished value, is in the store, but no step links to it. Pass the link to `observe` to connect the two. This also decides what is kept: [pruning old files](manage-data.md#pruning) deletes a file that no saved run links to.

## Growing files

`testerkit.files.stream` writes a file piece by piece, for a log or a long capture. `format` is required:

| `format` | What you write | File |
|---|---|---|
| `jsonl` | one JSON value for each line | `.jsonl` |
| `raw` | bytes | `.bin` |
| `tdms` | channel data, with `testerkit[tdms]` installed | `.tdms` |
| `h5` | HDF5 data, with `testerkit[hdf5]` installed | `.h5` |

An unknown format is an error (the end is left out):

```text
ValueError: testerkit.files.stream: unknown format 'mp4'. Known formats: h5, jsonl, raw, tdms.
```

Call `observe` with the open stream inside the `with` block, as the example does. The link is known as soon as the stream is open. If the test then fails with an error, the file is closed and keeps what was written.

## Related pages

- [Attach a file](../tests/attach-a-file.md): save a file from your own test.
- [Files screen](../operator-ui/files.md): find and open saved files.
- [File records](../reference/files-schema.md): the fields of a `.meta.json` file.
