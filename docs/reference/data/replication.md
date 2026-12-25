# Replication (`testerkit.replication`)

Two functions for forwarding events from one data dir's event log to another's: `read_segments` reads a bench's new events past a cursor, `ingest_replicated` writes them into a receiving data dir exactly once. A replication forwarder is a loop over these two verbs. TesterKit ships one: [`testerkit forward`](../cli.md#testerkit-forward) reads a bench's data directory and uploads it to a TesterKit server over HTTP. Use the two functions to write your own, for example to copy events between two data directories.

Both functions operate on the [event log](../../concepts/data/event-log.md)'s on-disk [Arrow IPC WAL segments](events-schema.md); `read_segments` is the only sanctioned direct reader of those raw files. Every other reader — the operator UI, `testerkit runs`, the [Query API](query-api.md) — reads through the receiving side's [DuckDB daemon](../../concepts/data/flight-streaming.md) index instead.

## `read_segments`

<!-- skip: next "pseudo-code: arguments elided or a bare signature" -->
```python
def read_segments(
    events_dir: Path, *, cursor: dict[str, int] | None = None, scanner: WalScanner | None = None
) -> pyarrow.Table | None
```

Reads every complete event batch under `events_dir` (a data dir's `events/` subdirectory — see [storage layout](../../concepts/data/data-stores.md#storage-layout)) and returns the rows past `cursor`, or `None` if there is nothing new.

- `cursor` maps `writer_key` to the last `event_offset` already read for that writer. A row is included when its `event_offset` is greater than the cursor's value for its `writer_key` (a writer absent from `cursor` starts from offset 0). Pass `cursor=None` (the default) to read everything.
- The returned table is sorted by `(writer_key, event_offset)` — the columns needed to compute the next cursor. Sort by `session_id` first if you need per-session ordering; `read_segments` does not do that grouping.
- A segment still being appended to can end in a torn (incomplete) record. `read_segments` returns only the complete batches from such a file; the torn tail is picked up on the next call once it's flushed.
- A standing forwarder passes one long-lived `WalScanner()` as `scanner`. It remembers each file's size, modification time and highest offset per writer, so a file that is unchanged and already fully past the cursor is not re-read on the next call. Without a scanner every call reads every file.
- Glob scope is one directory level: `events_dir/*/*.arrow` — every date-named subdirectory and the `_replicated` subdirectory (see below), each holding writer segments.

## Forwarding channel segments

`testerkit forward` sends channel data to the server in batches, one stream at a time. A stream is one channel in one session on one day, named `{date}/{channel}_{session}`. The reading half is public:

- `ChannelScanner().streams(channels_dir)` lists the segment files, grouped by stream and ordered by their numeric sequence number (the first file has none, then `_001`, `_002`, ... `_1000`). It caches each date directory's listing by the directory's modification time.
- `read_channel_file(file)` reads one closed segment. It returns `None` when the file is not a complete Arrow IPC stream yet.
- `parse_channel_segment_path(rel_path)` splits a segment path into `(channel_id, stream, seq)`.

A stream is a channel name plus its wiring, and each stream counts its own `sample_offset` from 0 within a session. A stream must reach the server in ascending `sample_offset` order and without skips. The server keeps only rows above the highest offset it already holds for that stream, so a resent or re-chunked batch lands each row once, while a lower offset sent after a higher one is dropped. A forwarder therefore stops a stream at the first segment it cannot read yet.

The forwarder's own cursor is `channels/_forward_cursor.json`: the highest segment sequence number accepted per stream. It is saved once per pass. A cursor file from 0.5.x (a list of sent paths) is converted on first read.

## Batching in `testerkit forward`

A channel stream sends once its pending segment files total `--channel-flush-bytes` (default 4 MiB) or the oldest was written `--channel-flush-age` seconds ago (default 60). An event writer sends once its pending rows reach `--event-flush-bytes` (default 1 MiB) or its oldest pending event is `--event-flush-age` seconds old (default 60). `--once` sends everything. Each also reads from an environment variable named in [the CLI reference](../cli.md#testerkit-forward).

`select_due_writers(table, now=..., min_bytes=..., max_age_s=...)` applies the event rule to a table returned by `read_segments`: it keeps every pending row of each due writer and drops the rest, so a held writer's cursor does not move.

Up to four streams upload in parallel; each stream has one request in flight. Segments that predate `sample_offset` are sent one file per request.

The event pass sends every event type in the log, including `run.materialized`; nothing is filtered out before sending.

## Live run pushes

While a run executes, `testerkit forward` pushes its rows to the server's live view as they change (`--live`, on by default; not used with `--once`). The runs push groups a sweep's vector rows into chunk documents of `--live-vector-bucket-width` sweep points (`TESTERKIT_LIVE_VECTOR_BUCKET_WIDTH`, default 16). A wider chunk means fewer documents written, which the server bills per document, but each change rewrites a larger document; a narrower one is the reverse. The per-push debug line and the summary logged at exit show the effect in documents and bytes. Set it before a run starts, because a chunk document's id embeds its bucket. Each push is followed by a wait before the same run is pushed again, so projecting a run normally takes no more than a set share of the bench's time: the wait is the last projection's wall time divided by the CPU share (20 times the cost at the default 0.05), capped at the maximum wait and raised to the minimum interval if that is longer. Above a 0.25 second projection the cap applies and the pusher's share rises to projection time divided by the cap. The per-push debug line shows `projection_ms` and `gate_ms`, and the summary at exit shows `gate_capped`, the number of pushes whose wait hit the cap. Settings, each also readable from an environment variable:

| Flag | Environment | Default | Reason |
|---|---|---|---|
| `--live-cpu-share` | `TESTERKIT_LIVE_CPU_SHARE` | 0.05 | Share of the time between pushes the pusher may spend projecting a run; between 0 and 1. |
| `--live-max-gate-s` | `TESTERKIT_LIVE_MAX_GATE_S` | 5 | Longest wait between two pushes of a run that the CPU share may impose, in seconds. |
| `--live-min-interval-s` | `TESTERKIT_LIVE_MIN_INTERVAL_S` | 3.5 | Shortest wait between two pushes of a run, in seconds; 0 turns the floor off. Bounds the push rate, and so the cloud write cost per watched run, however fast the bench folds. A lone change after a quiet period still goes out at once. |

The other live run settings are listed in [the CLI reference](../cli.md#testerkit-forward).

The live runs and channels requests are wire version 2, so a bench and a server from before 0.7 must be upgraded together. When the server answers a live route with `422 unsupported live wire version N`, the forwarder stops sending on that live route, logs one error for it that names the version it speaks (and the version the server accepts, when the server says), keeps what it has queued, and asks again every 5 minutes; it resumes once the versions match. The other live routes keep sending unless the server refuses them too. The upload is not affected.

## Forwarding runs

Each finished run file is uploaded once to `/ingest/runs`. The list of uploaded runs is `runs/_forward_cursor.json`: each run's id and content hash, and the date folder it was in. It is saved once per pass, also when the pass fails part-way. An entry is dropped only when its date folder no longer exists in `runs/runs/`; an entry with no recorded date stays. Runs the server set aside are logged in `runs/_forward_conflicts.jsonl`, one line as each is refused. `testerkit data prune --store runs` deletes a bench's run only when this list holds its id and content hash. A pass reads recent date folders, so after `testerkit data import` or `testerkit data promote` copies files in, the destination's next pass checks every date folder of all four stores and sends what its lists do not hold. Import does not copy the source bench's upload records.

## Changing servers

An event the server rejects is listed in `runs/_forward_conflicts.jsonl`, and `testerkit data prune` keeps its date folder.

An event file that cannot be read to its end, or whose header is damaged, does not stop the others. What can be read is sent. A file that its writer may still add to (the writing process runs and has not started a later file) is read again on the next pass. The forwarder notes any other. It sends a noted file whole again whenever the file changes, and the receiver drops the events it already holds. `testerkit data prune` keeps the date folder until the file is read to its end and the receiver has reported as `inserted` each event the forwarder had passed over: a receiver may drop an event that arrives behind the writer's offsets and count it as `deduped`.

The upload records do not know which server they belong to. After you point `testerkit forward` at a different server, run `testerkit forward --once --no-cursor` and let it finish before you run `testerkit data prune`: it sends every enabled store's full set to the new server without reading or writing the records.

## Forwarding files

Each file the bench creates is uploaded once to `/ingest/files`. The request carries the files-catalog columns under their local names — `uri`, `name`, `session_id`, `run_id`, `mime`, `extension`, `size_bytes`, `instrument_role`, `instrument_resource_name`, `attributes`, `schema_version` — and the file's creation time as `created_at` (UTC, timezone-aware) — the modification time of the blob on the bench — so the server records when the bench made the file, not when it received it. `FileRecord.created_at` holds that time. The cursor is `files/_forward_cursor.json`, the list of uploaded URIs. It is saved once per pass, also when the pass fails part-way, so the files the server accepted are recorded. An entry is dropped only when its date folder no longer exists in `files/`; a file that lands late in an old folder is still known.

With `--files` and live enabled (the defaults), `testerkit forward` also tells the server about files while the bench is still producing them, on its own thread, from signals the bench already emits. It sends to `POST /ingest/live/files`, and nothing in it is new data: there is no new event and no polling.

- **Discrete files** (`FileStore.write`): each catalog row the files daemon commits becomes one `on_bench` entry carrying the row's columns under their catalog names (`uri`, `name`, `mime`, `extension`, `size_bytes`, `session_id`, `run_id`, `instrument_role`, `instrument_resource_name`, `attributes` parsed from its JSON text, `created_at`) — everything but the local `path`. The forwarder subscribes to the daemon's committed rows and holds the daemon while it runs, so writes reach it.
- **Streaming files** (`open_stream`): a stream is keyed by its `uri`, which is valid from the sink's construction and rides every frame, so its first frame opens a `streaming` entry; `file.started` (matched to the stream by its `file_id`) adds the `name` and `format`; each stream frame the daemon publishes becomes append-only tail data carrying only the new bytes, as base64 chunks of at most `--live-files-chunk-max-bytes` (default and ceiling 512 KiB), with contiguous frames of one file coalesced into one chunk; `file.ended` becomes an `ended` entry with the final size. A tdms or h5 stream's frames carry no bytes, so they arrive as progress chunks with `data` null. When a frame starts past the next expected byte (the daemon's frame queue overflowed and dropped the oldest), the skipped range is sent as a gap. A `file.ended` whose frames are still in flight waits up to two seconds for them, then sends the missing range as a gap (`--live-files-ended-grace-s`).
- A streamed file's own catalog row, written when the sink closes, is sent as the catalog columns of its `ended` entry, not as a second discrete file. Frames of a file already sent are ignored.
- A discrete entry whose URI is already in the durable cursor is dropped before sending. Files created before the forwarder started are not announced live; they appear when uploaded.

Updates go out as soon as they are produced. While a request is in flight, new updates accumulate (adjacent chunks of one file merge) and go out together the moment it returns. The server caps a request at 400 documents (each file entry and each chunk is one) and 4 MiB. Settings, each also readable from an environment variable:

| Flag | Environment | Default | Reason |
|---|---|---|---|
| `--live-files-linger-ms` | `TESTERKIT_LIVE_FILES_LINGER_MS` | 0 | Wait this long after the first unsent update to pack more per request; trades latency for fewer requests. |
| `--live-files-max-in-flight` | `TESTERKIT_LIVE_FILES_MAX_IN_FLIGHT` | 1 | A file's chunks must arrive in order, so only 1 is supported; larger values are treated as 1. |
| `--live-files-chunk-max-bytes` | `TESTERKIT_LIVE_FILES_CHUNK_MAX_BYTES` | 524288 | Largest decoded data of one chunk; the server's per-document limit. |
| `--live-files-max-writes` | `TESTERKIT_LIVE_FILES_MAX_WRITES` | 400 | Documents per request; a larger backlog goes out as sequential requests. |
| `--live-files-ended-grace-s` | `TESTERKIT_LIVE_FILES_ENDED_GRACE_S` | 2 | How long a finished stream waits for frames still in flight before the missing bytes become a gap; longer means fewer spurious gaps but a later `ended`. |
| `--live-files-max-buffer-bytes` | `TESTERKIT_LIVE_FILES_MAX_BUFFER_BYTES` | 33554432 | Chunk data held while sends fail or lag; past it new chunks become gaps and a count is logged. |

Each send logs one line at debug level (entries, chunks, gaps, bytes, send time, documents written and skipped), and a summary at exit adds the counts of chunks turned into gaps (`overflowed`). A failed request is retried after a backoff and keeps everything accumulated; a 404 (the server has no live route) drops the updates, since the upload delivers the files regardless. Neither affects the upload.

### Live events

With live enabled (the default; not with `--once`), `testerkit forward` also tells the server about each event the moment the bench produces it, on its own thread. It sends to `POST /ingest/live/events`. Nothing in it is new data: there is no new event and no polling, and the entry is the local event envelope under its local names — `id`, `event_type`, `occurred_at`, `received_at`, `session_id`, `run_id`, `writer_key`, `event_offset` — with no payload. Events are discrete and keyed by `id`.

- The forwarder subscribes to new events only; events from before it started are not announced live, and arrive through the upload.
- An event is sent only if the upload would send it: it has a `writer_key` and an `event_offset`. Every event type qualifies, `run.materialized` included.
- An event already covered by the upload's cursor (`event_offset` at or below the writer's cursor) is dropped before sending.

Events go out as soon as they are produced. While a request is in flight, new events accumulate and go out together the moment it returns. The server caps a request at 400 events and 4 MiB. Settings, each also readable from an environment variable:

| Flag | Environment | Default | Reason |
|---|---|---|---|
| `--live-events-linger-ms` | `TESTERKIT_LIVE_EVENTS_LINGER_MS` | 0 | Wait this long after the first unsent event to pack more per request; trades latency for fewer requests. |
| `--live-events-max-in-flight` | `TESTERKIT_LIVE_EVENTS_MAX_IN_FLIGHT` | 1 | Requests go out in order, so only 1 is supported; larger values are treated as 1. |
| `--live-events-max-writes` | `TESTERKIT_LIVE_EVENTS_MAX_WRITES` | 400 | Events per request (the server's cap); a larger backlog goes out as sequential requests. |
| `--live-events-max-body-bytes` | `TESTERKIT_LIVE_EVENTS_MAX_BODY_BYTES` | 4194304 | Largest request body (the server's cap). |
| `--live-events-max-buffer` | `TESTERKIT_LIVE_EVENTS_MAX_BUFFER` | 10000 | Pending events held while sends fail or lag, about 3 MB of envelopes and many minutes of a busy bench; past it the oldest are dropped and a count is logged. |

Each send logs one line at debug level (events, bytes, send time, events written and skipped), and a summary at exit adds the counts of events already covered by the upload and of events dropped from a full buffer (`overflowed`). A failed request is retried after a backoff and keeps everything accumulated; a 404 (the server has no live route) drops the pending events, since the upload delivers them regardless. Neither affects the upload.

### Live channels

With `--channels` and live enabled (the defaults; not with `--once`), `testerkit forward` also tells the server about channel samples as the bench produces them (batched about once a second by default), on its own thread. It sends to `POST /ingest/live/channels`. Channels are streaming data, and nothing in the feed is new: there is no new event, field or polling. The forwarder subscribes to the channels daemon's live batches for every channel (starting the daemon if needed and holding it while `forward` runs), so it sees only samples produced after it attached; earlier samples arrive through the upload.

A request carries three lists, all under local names:

- `channels`: one descriptor per stream `(channel_id, session_id, wiring)` — `value_type`, `unit`, `hostname`, `instrument_role`, `instrument_resource_name`, `instrument_channel`, `uut_pin` and `site` from the daemon's channel registry, the stream's `wiring` tag (eight hex characters, empty for an unwired stream), and the channel's `attributes` (null when it has none). It is sent when a stream is first seen, and again if it changes. When a batch arrives for a stream the registry does not list yet, the forwarder reads the registry, and holds that stream's samples until it does.
- `chunks`: consecutive samples of one stream (a channel name plus its wiring, and its site in a multi-site launch) in one session, one list per column (`sample_offset`, `received_at`, `sampled_at`, `value`, `source_method`, `unit`, `sample_interval`). `value` is the local JSON text, unchanged. `lo` and `hi` are the first and last `sample_offset` of the chunk. Each chunk carries its stream's `wiring` and `site`.
- `gaps`: inclusive `sample_offset` ranges the bench could not deliver live, each with the stream's `wiring` and `site`. The daemon's live feed drops its oldest batches when a subscriber falls behind, and an offset jump within a stream is that loss. Every batch of the daemon's live feed carries a `wiring` column (the stream's eight-character wiring tag, empty for an unwired stream), and the forwarder keys its descriptors, replay and gap tracking by channel, session and wiring, so two wirings of one channel are two descriptors, each counting its own offsets without dropped rows or false gaps. A sample the forwarder's own buffer could not hold is sent as a gap too. The upload still carries every gap's samples.

Every sample belongs to a session. A row with no `session_id` is logged and skipped, never sent as null.

Samples wait up to the linger (1 second by default; 0 sends as soon as produced) after the first unsent one, so a request carries about a second of samples. While a request is in flight, new samples accumulate, adjacent samples of one stream join one chunk, and the lot goes out the moment it returns. Each descriptor and each chunk is one document on the server; a request holds at most 400 documents and 4 MiB. Settings, each also readable from an environment variable:

| Flag | Environment | Default | Reason |
|---|---|---|---|
| `--live-channels-linger-ms` | `TESTERKIT_LIVE_CHANNELS_LINGER_MS` | 1000 | Wait this long after the first unsent sample to pack more per request; trades latency for fewer requests and fuller documents. 0 sends as soon as produced. |
| `--live-channels-max-in-flight` | `TESTERKIT_LIVE_CHANNELS_MAX_IN_FLIGHT` | 1 | Requests go out in order, so only 1 is supported; larger values are treated as 1. |
| `--live-channels-max-writes` | `TESTERKIT_LIVE_CHANNELS_MAX_WRITES` | 400 | Documents per request (the server's cap); a larger backlog goes out as sequential requests. |
| `--live-channels-chunk-max-bytes` | `TESTERKIT_LIVE_CHANNELS_CHUNK_MAX_BYTES` | 524288 | Largest encoded chunk; the server's per-document limit. Smaller chunks mean more documents per sample. |
| `--live-channels-max-buffer-bytes` | `TESTERKIT_LIVE_CHANNELS_MAX_BUFFER_BYTES` | 33554432 | Sample data held while sends fail or lag; past it new samples become gaps and a count is logged. |
| `--live-channels-descriptor-refresh-ms` | `TESTERKIT_LIVE_CHANNELS_DESCRIPTOR_REFRESH_MS` | 1000 | Shortest wait between two registry reads while a channel has no descriptor yet; trades daemon load against the delay of a late-registering channel's first live samples. |

Each send logs one line at debug level (channels, chunks, gaps, samples, bytes, send time, documents written and skipped), and a summary at exit adds the counts of samples turned into gaps by a full buffer (`overflowed`) and of rows skipped for lacking a session. A failed request is retried after a backoff and keeps everything accumulated; a 404 (the server has no live route) drops the pending samples (later samples are sent again as they arrive), since the upload delivers them regardless. Neither affects the upload.

## `ingest_replicated`

<!-- skip: next "pseudo-code: arguments elided or a bare signature" -->
```python
def ingest_replicated(data_dir: Path, table: pyarrow.Table) -> BatchDisposition
```

Ingests a table of events — as returned by `read_segments` on the sending side — into the event store under `data_dir` (the receiving data dir itself, not its `events/` subdirectory — note the asymmetry with `read_segments`). Empty input (`table.num_rows == 0`) returns a zero-valued `BatchDisposition` without touching the receiving store.

Three things happen, in order:

1. **Stamp.** Every row's `json` payload gets `"replicated": true` added. A session that has already received a `session.ended` event is sealed on the receiver; further event writes for that session are rejected as unexpected producer activity. The `replicated` stamp exempts these rows from that rejection, since they are known events from another data dir's log arriving after the fact, not a live producer writing past the end of its own session.
2. **do_put.** The stamped batch is sent to the receiving events [DuckDB daemon](../../concepts/data/flight-streaming.md) over Arrow Flight, and its per-batch acks — folded across every input record batch into one `BatchDisposition` — are the return value. The daemon inserts by `id` with `ON CONFLICT DO NOTHING`, so re-sending a batch that already landed is a no-op rather than a duplicate row. do_put runs before the WAL write below so the `inserted` / `deduped` split reflects the true insert result.
3. **Dual-write to WAL.** The stamped batch is written as a new segment under `data_dir/events/_replicated/`, using `EVENT_WAL_SCHEMA`, so the events survive a rebuild of the receiver's DuckDB index (which is otherwise discarded and re-derived from the WAL). That segment is also picked up by the receiver's own background ingest and deduped against the rows already inserted in step 2.

Because the WAL segment is re-ingested in the background, a later call's rows can occasionally be reported as `deduped` rather than `inserted` when a background scan reads a segment before that call's do_put — both counts mean the row is durably present, so cursor advancement is unaffected (see below).

## `BatchDisposition`

Returned by `ingest_replicated`, and by the receiving daemon's do_put ack in general.

| Field | Type | Meaning |
|-------|------|---------|
| `inserted` | `int` | Rows landed as new. |
| `deduped` | `int` | Rows already present (same `id`); dropped by `ON CONFLICT DO NOTHING`. |
| `rejected_ids` | `list[str]` | Event `id`s dropped for a reason other than dedup (a producer write rejected against an already-sealed session). |

`inserted + deduped + len(rejected_ids)` accounts for every row submitted.

**Cursor advancement.** Advance the read cursor on `inserted` + `deduped` rows only, never on `rejected_ids`. Both `inserted` and `deduped` mean the event is durably present on the receiver — a resend after a crash lands in `deduped`, not `inserted`, but is equally safe to advance past. `rejected_ids` means the row did not land; do not treat it as consumed.

## Constants

| Name | Value source | Use |
|------|--------------|-----|
| `EVENT_WAL_SCHEMA` | The event log's Arrow IPC envelope schema (see [envelope columns](events-schema.md#envelope-columns)) | Pass to `pyarrow.ipc` when reading segments directly, or when constructing a table to hand to `ingest_replicated`. |
| `EVENT_LOG_SCHEMA_VERSION` | The envelope's `schema_version` stamp (see [version stamping](events-schema.md#version-stamping)) | Compare against a segment's own stamp before assuming it matches `EVENT_WAL_SCHEMA`. |
| `EVENT_CATALOG_VERSION` | The event payload catalog's `event_catalog_version` stamp | Same, for the payload catalog rather than the envelope. |

## Identity across the hop

`id` (the dedup key), `occurred_at` (when the source raised the event), `writer_key`, and `event_offset` are carried through `ingest_replicated` unchanged — a replicated row keeps the identity it had on the sending side. `received_at` and the daemon-assigned `event_number` are re-stamped by the receiving daemon: both are defined as per-daemon-local (when the receiver's store accepted the row, and that store's own insert-order position), so re-stamping them on ingest is correct rather than a loss of information.

## Usage sketch

A forwarder loop of your own, reading a bench's `events/` dir and pushing into a server's data dir:

```python
from pathlib import Path
from testerkit.replication import read_segments, ingest_replicated

bench_events_dir = Path("/bench/data/events")
server_data_dir = Path("/server/data")

cursor: dict[str, int] = {}
while True:
    new = read_segments(bench_events_dir, cursor=cursor)
    if new is not None:
        disposition = ingest_replicated(server_data_dir, new)
        for writer_key, offset in zip(
            new.column("writer_key").to_pylist(), new.column("event_offset").to_pylist()
        ):
            cursor[writer_key] = max(cursor.get(writer_key, -1), offset)
        if disposition.rejected_ids:
            ... # log, do not advance past these
```

In a forwarder of your own, moving the table from `read_segments` on the bench to the process that calls `ingest_replicated` on the server (a file copy, a message queue, an HTTP call) is yours to build. `testerkit forward` does that step itself, to a TesterKit server only.

## See also

- [Event log concept](../../concepts/data/event-log.md) — why events are the source of truth, and how the log is consumed
- [Events schema](events-schema.md) — the envelope columns, segment rotation, and version stamps carried by every WAL segment
- [Flight streaming](../../concepts/data/flight-streaming.md) — the DuckDB daemon and Arrow Flight transport `ingest_replicated` writes through
- [Data stores](../../concepts/data/data-stores.md) — the on-disk layout of a data dir, including where `events/` sits
- [Query API](query-api.md) — the read path every other consumer of replicated events uses, instead of reading WAL segments directly
