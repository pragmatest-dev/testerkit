# Query Channel Data

Channel data stores time-series readings — waveforms, voltage traces, temperature logs. Query it via MCP tool, HTTP API, or Python.

> **Prerequisites.** Channel data already written under `<data_dir>/channels/` — readings captured automatically when an instrument is driven through TesterKit, or written explicitly via `context.observe()`. See [Data stores](../../concepts/data/data-stores.md). Empty stores return empty results, not errors. For the HTTP path, `testerkit serve` must be running.

Get a `session_id` from `testerkit runs` or the run report; channels share their run's session. Use the first 8 characters (e.g., `"3f9a1c2b"`) to filter to one run.

## One name, several wirings

A channel read through a fixture connection is one stream per wiring. Reading `v_sense` through the DMM at TP1 and then at TP2 gives two streams with one name. Asking for `v_sense` returns both; add `uut_pin` (or `instrument_role`, `instrument_channel`) to narrow to one. An empty `uut_pin` selects the stream with no pin.

An instrument read and a `ctx.stream` of the same name are also two streams: the read carries the instrument role (and the connection's channel and pin, inside a `connections` iteration); a `ctx.stream` with no role carries none. `v_sense` read by `dmm` and streamed by the test therefore lists twice, once as `v_sense · dmm` and once as `v_sense`. `uut_pin=""` selects the one with no pin.

A multi-site run writes each site's streams separately. Sites that write the same name and wiring in one session are one stream per site, each counting its own `sample_offset` from 0, so no site's samples are dropped. Add `site` to narrow to one site; an empty `site` selects the streams written outside a multi-site run. The site is its name when the fixture names its sites, else its index.

A `channel://` link to one sample lists all three wiring fields, each empty when the stream has none (`channel://v_sense?session=…&sample_offset=3&instrument_role=&instrument_channel=&uut_pin=`), and `site` when the stream has one. A whole-channel link stays short. A sample link with none of the wiring fields was recorded before wiring existed: it opens the name's only stream in that session, and when the name has several streams the response says "this link predates wiring and matches N streams" and links to the name.

A channel name cannot contain `~`: it separates the name from the wiring in the segment file name, and a name with one is rejected like a name with `/` or `..`.

When a name matches more than one stream, the HTTP and MCP response lists them: `{"channel_id": "v_sense", "streams": [{"instrument_role": ..., "instrument_channel": ..., "uut_pin": ..., "data": [...]}, ...]}`; a stream written by a site of a multi-site run also lists its `"site"`. When one stream matches, the response keeps the single `data` list.

## One name, several kinds

Each stream holds values of one kind per session: `number` (whole numbers and floats), `bool`, `text`, `array` or `record` (a dict). A later session may write another kind under the same name. The channel list then has one entry per stream and kind, each with its `kind`.

Add `kind` to read one of them. A read that covers kinds that cannot be read together is an error that names the kinds present: pass `kind`, or `session_id` to read one session. Any other word for `kind` is an error that lists the five.

## MCP Tool: `testerkit_channels`

```text
# Get channel data
testerkit_channels(channel_id="dmm.voltage")

# Filter to a session
testerkit_channels(channel_id="scope.ch1_waveform", session_id="3f9a1c2b")

# Last 100 readings
testerkit_channels(channel_id="dmm.voltage", last_n=100)

# Point cap for charts
testerkit_channels(channel_id="scope.ch1_waveform", max_points=500)

# One wiring of a name read at several pins
testerkit_channels(channel_id="v_sense", uut_pin="TP2")

# Only the sessions that wrote text under this name
testerkit_channels(channel_id="status", kind="text")
```

## HTTP API

```bash
# List all known channels
curl http://localhost:8000/api/channels

# Get channel data
curl http://localhost:8000/api/channels/dmm.voltage

# With filters
curl "http://localhost:8000/api/channels/scope.ch1?session_id=3f9a1c2b&max_points=500"

# Time range — HTTP uses since/until (Python uses start/end)
curl "http://localhost:8000/api/channels/dmm.voltage?since=2026-03-10T14:00:00&until=2026-03-10T15:00:00"

# One wiring of a name read at several pins
curl "http://localhost:8000/api/channels/v_sense?uut_pin=TP2"

# One kind of a name written with several
curl "http://localhost:8000/api/channels/status?kind=text"
```

## Python: `channels.query`

The simplest entry point — no file paths to wire up; you just name the channel:

```python
import testerkit.channels as channels

table = channels.query("dmm.voltage", last_n=500)  # PyArrow Table
tp2 = channels.query("v_sense", uut_pin="TP2")  # only the stream wired to TP2
words = channels.query("status", kind="text")  # only the sessions that wrote text
```

`query` is the pull verb: call it once for a report, or poll it in your own loop for a refreshing sparkline. For push (react as data lands) use `channels.latest` or `channels.live` instead — see [Choosing a channel verb](choosing-a-channel-verb.md).

### Plotting the result

The returned table has columns: `received_at`, `sampled_at`, `value`, `source_method`, `session_id`, `sample_interval`. Use `received_at` for the time axis and `value` for the signal:

```python
import testerkit.channels as channels
import matplotlib.pyplot as plt

t = channels.query("scope.ch1_waveform", max_points=500).to_pandas()
plt.plot(t["received_at"], t["value"])
plt.show()
```

`max_points` caps how many rows come back so charts stay fast and still show every peak and valley — set it when plotting (e.g. `max_points=500`); omit it for analysis when you need every sample. Channels are always stored raw; `max_points` reduces only the rows returned. The reduction is M4: the window's time range is cut into buckets and each bucket keeps its first, last, minimum and maximum row, so a single-sample spike survives and nothing is smoothed or invented. The result holds at most `max_points` rows and can hold fewer (a non-numeric channel keeps each bucket's first and last row only). The operator UI's channel page applies the same reduction to what it draws, but only above the `channels.display_max_points` limit in `testerkit.yaml` (default `20000`); at or below it every row is drawn.

### Filtering by session and time

```python
from datetime import datetime, UTC

table = channels.query(
    "dmm.voltage",
    session_id="3f9a1c2b",            # first 8 chars of a session UUID
    start=datetime(2026, 3, 10, 14, tzinfo=UTC),
    end=datetime(2026, 3, 10, 15, tzinfo=UTC),
    last_n=1000,
    max_points=500,
)
```

Note: Python uses `start`/`end`; the HTTP API uses `since`/`until`. Copying a `curl` filter directly to Python requires renaming these parameters.

## Cross-Process via `ChannelClient`

To query channels written by a different machine, connect to that machine's channel daemon:

```python
from testerkit.data.channels.client import ChannelClient

client = ChannelClient("grpc://<host>:8815")

table = client.query("dmm.voltage", max_points=500)

# List available channels
descriptors = client.channels()
client.close()
```

## Query Parameters

| Parameter | Description | Python | HTTP |
|-----------|-------------|--------|------|
| `channel_id` | Channel name | *required* | URL path |
| `session_id` | Filter to session (8-char prefix match) | `session_id=` | `?session_id=` |
| Time range start | Filter rows on or after this time | `start=datetime` | `?since=ISO` |
| Time range end | Filter rows on or before this time | `end=datetime` | `?until=ISO` |
| `last_n` | Last N rows only | `last_n=int` | `?last_n=int` |
| `max_points` | Row cap for charts (M4) | `max_points=int` | `?max_points=int` |
| `instrument_role` | Only the stream read by this instrument role | `instrument_role=` | `?instrument_role=` |
| `instrument_channel` | Only the stream read on this instrument channel | `instrument_channel=` | `?instrument_channel=` |
| `uut_pin` | Only the stream wired to this UUT pin; empty for streams with no pin | `uut_pin=` | `?uut_pin=` |
| `site` | Only the stream written by this site of a multi-site run; empty for streams outside one | `site=` | `?site=` |
| `kind` | Only the sessions that wrote this kind: `number`, `bool`, `text`, `array`, `record` | `kind=` | `?kind=` |

Filters apply in order: kind → session → time range → last_n → max_points.

## See also
- [Choosing a channel verb](choosing-a-channel-verb.md) — when to use query vs latest/live/window
- [Data stores](../../concepts/data/data-stores.md) — where channels fit and how channel display reduction works
- [Flight streaming](../../concepts/data/flight-streaming.md) — cross-process access model
