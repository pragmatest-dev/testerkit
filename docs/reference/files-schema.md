# File records

TesterKit keeps a copy of each [file](../data/files.md) saved during a test, such as a photo of the board, and beside it a small JSON file that describes it.

## Folder layout

```text
data/files/
├── 2026-12-26/
│   └── <session>/
│       ├── vendor_capture.bin
│       ├── vendor_capture.bin.meta.json
│       ├── packages.json
│       ├── packages.json.meta.json
│       ├── run_config.yaml
│       └── run_config.yaml.meta.json
├── _content/
│   ├── <sha256>.png
│   └── <sha256>.png.meta.json
```

- `data` is the project's [data directory](../data/data-directory.md).
- The date is the day the file was saved, in UTC.
- `<session>` is the full ID of the [session](../data/sessions.md).
- `run_config.yaml` is the [run configuration](run-config-file.md).
- `packages.json` lists the packages installed when the run started, as `packages`: a list of `name` and `version`.
- `_content` holds the files that are [kept once](../data/files.md#files-kept-once), such as a prompt's picture, each named after its contents. In a link: `file://_content/<sha256>.png`.

A second file of the same name in a session gets a number: `shot.bin`, `shot_2.bin`. In a [link](../data/files.md#links-from-readings), `file://` stands for `data/files/`.

## Record fields

The record has the name of its file plus `.meta.json`:

```json
{
  "mime": "application/octet-stream",
  "extension": ".bin",
  "size_bytes": 11,
  "attributes": {"nplc": 1},
  "instrument_role": "",
  "instrument_resource_name": null,
  "run_id": "3fd3b184-…",
  "schema_version": "0.2"
}
```

| Field | What it holds |
|---|---|
| `mime` | the [media type](https://www.iana.org/assignments/media-types/media-types.xhtml) |
| `extension` | the ending of the file name |
| `size_bytes` | the size |
| `attributes` | the named facts your test gave with the file, here the integration time of the meter in power-line cycles (`nplc`) |
| `instrument_role` | the [role](../stations/roles.md) of an instrument; TesterKit leaves it empty |
| `instrument_resource_name` | the [address](../stations/addresses.md) of an instrument; TesterKit leaves it empty |
| `run_id` | the [run](../runs/runs.md); `null` for a file saved with `observe`, whose run has the link instead |
| `schema_version` | the version of this layout |

The type of the value decides the ending and the media type:

| Value | `extension` | `mime` |
|---|---|---|
| `bytes` | `.bin` | `application/octet-stream` |
| a `Path` | the file's own | `application/octet-stream` |
| an image from the Pillow library | `.png` | `image/png` |
| a Pydantic model | `.json` | `application/json` |
| a `Waveform` or `XYData` | `.npz` | `application/x-numpy-npz` |
| a NumPy array | `.npy` | `application/x-numpy-npy` |
| a pandas table | `.parquet` | `application/vnd.apache.parquet` |
| a PyArrow table | `.arrow` | `application/vnd.apache.arrow.stream` |
| another object | `.pkl` | `application/x-python-pickle` |

A file [written piece by piece](../data/files.md#growing-files) has the ending and the type of its `format`: `.bin` for `raw`, `.jsonl` with `application/x-ndjson`, `.tdms` with `application/vnd.ni.tdms`, and `.h5` with `application/x-hdf5`.
