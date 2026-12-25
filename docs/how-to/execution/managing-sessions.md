# Managing Sessions

Open a session to use instruments outside pytest — in a script, a notebook, or the operator UI. This guide shows how to open a session, query it, and prune old session data. For what a session is, see [Sessions](../../concepts/data/sessions.md).

## Starting a Session

### With `connect()` (scripts, notebooks)

```python
from testerkit import connect

with connect("cell-7") as station:
    dmm = station.instrument("dmm")
    v = dmm.measure_voltage()
    print(f"Session: {station.session_id}")
# Leaving the with-block closes the session and disconnects instruments
```

Leaving the `with` block ends the session for you. In a notebook where a `with` block is awkward, call `station.start()` after `connect(...)` and `station.stop()` when you're done.

### With pytest

Sessions are created automatically by the TesterKit pytest plugin. Each pytest run gets its own session, which records the station and operator; the UUT is on the test run. In a multi-site launch all sites share one session, with one test run per site.

## Session Metadata

Every session records the station, operator, and config it ran under (see [event types](../../reference/data/event-types.md) for the fields). Query it to answer questions like:

- What station was used?
- Who was the operator?
- What firmware was on the UUT?
- What was the station config at that time?

## Querying Sessions

### MCP Tool

```text
# List all sessions
testerkit_sessions()

# Get events for a specific session
testerkit_events(session_id="abc12345-...")
```

### HTTP API

```bash
# List sessions
curl http://localhost:8000/api/sessions

# Session detail (all events)
curl http://localhost:8000/api/sessions/abc12345-1234-5678-abcd-1234567890ab
```

### Python

```python
from testerkit.queries import EventStore

store = EventStore()
try:
    # All sessions (returns SessionStarted event dicts)
    # SessionStarted carries session/station/operator fields only — UUT lives on RunStarted.
    sessions = store.sessions()
    for s in sessions:
        print(f"{s['station_definition']} - {s.get('operator_id')} - {s['occurred_at']}")

    # Events for one session — take an id from the list above
    events = store.events(session_id=sessions[0]["session_id"])
finally:
    store.close()
```

To get UUT serials, query `RunStarted` events for the session:

```python
runs = store.events(session_id=session_id, event_type="run.started")
for r in runs:
    print(f"{r['uut_serial_number']} ({r.get('uut_part_number')})")
```

## Data Retention

Session data is stored in date-partitioned directories under `<data_dir>/events/`. Nothing is deleted automatically — TesterKit keeps everything until you prune it. Use `testerkit data prune`:

```bash
# Preview what a 90-day cutoff would delete — nothing is removed
testerkit data prune --older-than 90d --store all --dry-run

# Prune data older than 90 days (run the preview first — this is permanent)
testerkit data prune --older-than 90d --store all
```

`--store` is required and names what to prune: `channels`, `files`, `events`, `runs` (repeatable) or `all`. Without `--dry-run`, the prune is permanent.

When the prune removes session event files, it also removes those sessions from the event index (their events, and the records that mark them open, ended or already read), then rebuilds the index file so the disk space comes back. A date folder is deleted only when every event in it is known to have reached the server. A kept folder keeps its sessions in the index. The prune prints how many folders it kept and why, then each folder with the file that keeps it. Where a reason says waiting does not help, the folder stays until the cause is fixed:

- it holds events `testerkit forward` has not sent, which includes every folder on a bench that has never run `testerkit forward`;
- it holds events the server rejected (listed in `runs/_forward_conflicts.jsonl`);
- it had a file `testerkit forward` could not read, and the server has not confirmed it stored all of its events (a server may not take events that arrive late);
- it holds a file that cannot be read to its end, such as one without read permission, a damaged one, or one a stopped process left half written;
- it holds a file that is still being written;
- it holds a file from TesterKit 0.1, which `testerkit forward` cannot upload.

A session that also has an event file in a kept date folder stays in the index. The rebuild restarts the events data process, so a running UI or script reconnects by itself on its next query. Nothing is removed unless you run the prune.

### Pruning runs

`--store runs` removes run files in date folders older than the cutoff, from both run folders: `runs/runs/<date>` (pytest runs) and `runs/<date>` (runs saved through the Python client). The removed runs also leave the runs index, so Results stops listing them.

What happens next depends on whether the bench uploads with `testerkit forward`:

- **A bench that has never uploaded** (it has none of the files `testerkit forward` writes in the data folder) prunes by age, but keeps run files that cannot be read.
- **A bench that uploads** deletes a run older than the cutoff only when the uploader's list of sent runs holds it with the same content. The prune prints how many runs it kept and why. It always keeps:
  - runs not on the list (never sent, or sent before the file changed);
  - runs the server set aside (listed in `runs/_forward_conflicts.jsonl`);
  - runs saved through the Python client, which never uploads;
  - run files that cannot be read.

If you changed servers, run `testerkit forward --once --no-cursor` and let it finish before pruning: the upload records do not know which server they belong to. After `testerkit data import` or `testerkit data promote` copies runs in, the next `testerkit forward` pass checks every date folder and sends the runs not on the list; prune keeps them until then.

Runs are pruned last, so one `--store all` prune does not delete the files and channel data of runs that are still stored. Prune again to remove data that only a just-deleted run referenced.

If any run file under either folder cannot be read, `--store files` and `--store channels` delete nothing and name that run, because the data it uses is unknown. Fix or remove the damaged run, then prune again.

## See also
- [Sessions Concept](../../concepts/data/sessions.md) — Why sessions exist
- [connect() reference](../../reference/runtime/connect.md) — full API surface
- [Querying Events](../data/querying-events.md) — Event query patterns
