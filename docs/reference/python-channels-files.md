# Channels and files

The functions of `testerkit.channels` and `testerkit.files`. A [channel](../data/channels.md) is a series of samples saved over time. A [file](../data/files.md) is anything else you attach, such as a photo or a log.

They work in a test and in a [`connect`](python-connect.md) block. In a test, [`observe` and `stream`](python-verbs.md#observe) are usually enough. In a `connect` block inside a test, a file goes into the session of the test, and a channel sample into that of the block.

```python
# channels_example.py
import time

from testerkit import channels, connect, files

with connect("bench_01", mock=True) as station:
    session = str(station.session_id)
    channels.declare("board.temperature", unit="degC")
    channels.write("board.temperature", 24.8)
    with channels.stream("board.current") as sink:
        for reading in [0.041, 0.042, 0.043]:
            sink.write(reading)
    time.sleep(1)
    table = channels.query("board.current", session_id=session)
    print(table.column("value").to_pylist())

    with files.stream("steps", format="jsonl") as log:
        log.write({"event": "settled", "seconds": 0.1})
    print(log.uri.rsplit("/", 1)[-1])
```

`bench_01` is a station file, and `mock=True` replaces its instruments with [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values. The program doesn't use them. It prints:

```text
[0.041, 0.042, 0.043]
steps.jsonl
```

Outside a test and a `connect` block, writing raises `RuntimeError`:

```text
No active ChannelStore.
  - Run inside a pytest session (the ``context`` fixture wires it).
  - Open a connection: ``with connect(<station>) as station: ...``.
```

## Channel writes

These parameters mean the same in each function:

| Parameter | Meaning |
|---|---|
| `name` | the channel |
| `namespace` | a prefix: `namespace="psu"` and `current` give `psu.current` |
| `instrument_role`, `instrument_channel`, `uut_pin` | where the signal comes from. Samples with other values here form a separate series under the same name |

The unit of a series is fixed for the session by the first write or `declare` that gives one, and the type of its values by the first write. A different one raises `ValueError`. Integers and floats go together: from the first float on, all values are saved as floats, and an integer above 2^53 that could change is refused. In a record, and in a list of lists, a float after an integer is refused, so write `1.0`.

### `channels.declare`

`channels.declare(name: str, *, unit: str | None = None, instrument_role: str = '', instrument_resource_name: str = '', attributes: dict[str, Any] | None = None, namespace: str | None = None, instrument_channel: str = '', uut_pin: str = '') → None`

Sets the unit and other facts of a channel before its first sample. `instrument_resource_name` is the instrument's address, and `attributes` a dictionary of your own facts. Without `declare`, the first write creates the channel.

### `channels.write`

`channels.write(name: str, sample: Any, *, namespace: str | None = None, instrument_role: str = '', instrument_channel: str = '', uut_pin: str = '') → str`

Adds one sample: a number, text, a list of numbers or a dictionary. Returns the channel's address.

### `channels.write_many`

`channels.write_many(name: str, samples: Sequence[tuple[Any, datetime | None]], *, namespace: str | None = None, instrument_role: str = '', instrument_channel: str = '', uut_pin: str = '') → str`

Adds several samples at once. Each is a pair of the value and the time the instrument took it, or `None` for the time. Returns the channel's address.

### `channels.stream`

`channels.stream(name: str, *, namespace: str | None = None, instrument_role: str = '', instrument_channel: str = '', uut_pin: str = '') → ContextManager[sink]`

For a `with` block that adds many samples. The object it gives has `write(sample)`, `close()`, `channel_id` and `uri`. Samples are saved in groups, and the end of the block saves the rest. If the session ends first, it saves the rest. A write after that raises `RuntimeError`, and so do `channels.write` and `channels.declare` once the session has ended. A group that can't be saved, such as one of text and numbers mixed, raises at the next `write` or at the end of the block.

## Channel reads

Reading needs no connection to a station. While the [index](../data/manage-data.md#index-rebuild) of a store is being built, a read waits, gives one warning, and raises `testerkit.IndexNotReadyError` if no further file is read for 60 seconds. `channels.index_built()` and `files.index_built()` say whether the index is complete, without waiting. Reading finds the data of the project in the current folder. A sample can be read a moment after it was written, so the example waits a second. These parameters choose samples in every read function:

| Parameter | Meaning |
|---|---|
| `instrument_role`, `instrument_channel`, `uut_pin`, `site_index` | only series with this value; `""` is those with none, and `None`, the default, is all. `site_index` is the number of the [site](../fixtures/sites.md), from 0 |
| `kind` | only `number`, `bool`, `text`, `list` or `dict` samples |

```text
ValueError: unknown channel kind 'float'; one of: number, bool, text, array, record
```

### `channels.query`

`channels.query(name: str, *, namespace: str | None = None, session_id: str | None = None, start: datetime | str | None = None, end: datetime | str | None = None, last_n: int | None = None, max_points: int | None = None, instrument_role: str | None = None, instrument_channel: str | None = None, uut_pin: str | None = None, site_index: int | Literal[""] | None = None, kind: str | None = None) → pa.Table`

Returns saved samples as an [Arrow table](https://arrow.apache.org/docs/python/generated/pyarrow.Table.html) with the columns `received_at`, `sampled_at`, `value`, `driver_method`, `session_id` and `sample_interval_seconds`. A channel that doesn't exist gives an empty table and a warning, `No channel named "v_rial".`, once for each name. `start` and `end` take a `datetime` or text such as `"2026-12-24"` or `"2026-12-24T13:30:00"`; without an offset the time is UTC.

| Parameter | Meaning |
|---|---|
| `session_id` | one [session](../data/sessions.md); left out, all of them |
| `start`, `end` | the time range |
| `last_n` | the newest samples only |
| `max_points` | thins the result out for a chart |

### `channels.latest`

`channels.latest(name: str, callback: Callable[[ChannelSample], None], *, namespace: str | None = None, instrument_role: str | None = None, instrument_channel: str | None = None, uut_pin: str | None = None, site: str | None = None, kind: str | None = None) → Callable[[], None]`

Calls `callback` with the newest sample each time one arrives, and skips older ones if your code is slower. The sample has `channel_id`, `value`, `unit`, `received_at` and `session_id`. For a list channel, `value` is the list and `sample_interval_seconds` the seconds between its values, as `channels.query` gives them. Returns a function that ends the subscription.

### `channels.live`

`channels.live(name: str, callback: Callable[[pa.RecordBatch], None], *, namespace: str | None = None, max_hz: float | None = None, instrument_role: str | None = None, instrument_channel: str | None = None, uut_pin: str | None = None, site: str | None = None, kind: str | None = None) → Callable[[], None]`

Calls `callback` with every new sample, in groups, each an [Arrow record batch](https://arrow.apache.org/docs/python/generated/pyarrow.RecordBatch.html). The `value` column holds what `channels.query` returns, so numbers for a numeric channel. `max_hz` limits the calls per second; samples that arrive in between are passed on together. Returns a function that ends the subscription.

### `channels.window`

`channels.window(name: str, callback: Callable[[pa.RecordBatch], None], *, duration: float, namespace: str | None = None, max_hz: float | None = None, instrument_role: str | None = None, instrument_channel: str | None = None, uut_pin: str | None = None, site: str | None = None, kind: str | None = None) → Callable[[], None]`

As `live`, but starts with the samples of the last `duration` seconds.

[Read channel data](../data/read-channel-data.md) has examples.

## File writes

These parameters mean the same in both functions:

| Parameter | Meaning |
|---|---|
| `name` | the file name, without its ending |
| `namespace` | a prefix, as for channels |
| `session_id` | the session the file belongs to. In a test and in a `connect` block it is known |
| `vector_id` | the id of a vector; its first 8 characters go in front of the file name |
| `attributes` | a dictionary of your own facts, saved with the file |

### `files.write`

`files.write(name: str, value: Any, *, namespace: str | None = None, session_id: str | None = None, vector_id: str | None = None, attributes: dict[str, Any] | None = None) → str`

Saves a value as a file and returns its address, which starts with `file://`. A name used twice gets a new file, so the second `shot` is `shot_2`, also when [`files.backend`](../data/storage-settings.md) puts files in another place. The value decides the format:

| Value | File |
|---|---|
| bytes | `.bin` |
| `Path` of a file | a copy with the same ending |
| `Waveform`, `XYData` | `.npz` |
| image from Pillow | `.png` |
| Pydantic model | `.json` |
| pandas table | `.parquet` |
| NumPy array | `.npy` |
| Arrow table | `.arrow` |
| anything else, also text and dictionaries | `.pkl`, Python's pickle format, with a warning |

For text, write `text.encode()`. A path written as text is saved as text.

### `files.stream`

`files.stream(name: str, *, format: str, namespace: str | None = None, session_id: str | None = None, vector_id: str | None = None, attributes: dict[str, Any] | None = None) → ContextManager[sink]`

For a `with` block that adds to one file piece by piece. `format` is `raw` for bytes, `jsonl` for one JSON value per line (a text is written as it is), `tdms` or `h5`. The last two need `testerkit[tdms]` and `testerkit[hdf5]`. The object it gives has `write(chunk)`, `close()`, `uri` and `byte_offset`, the bytes written so far.

```text
ValueError: testerkit.files.stream: unknown format 'zip'. Known formats: h5, jsonl, raw, tdms. Register a custom format with testerkit.data.files.streaming.register_format(name, fmt).
```

## Related pages

- [Attach a file](../tests/attach-a-file.md) and [Stream a signal](../tests/stream-a-signal.md): the same from a test.
