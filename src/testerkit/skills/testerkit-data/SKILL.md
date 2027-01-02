---
name: testerkit-data
description: Use when a user wants to read, query, or export existing TesterKit test data — runs, steps, measurements, channels, files, or events — or understand the data stores and how to access them (models, CLI, Query API, MCP). Not computing a statistic across runs (that's testerkit-analysis) and not diagnosing why one run failed (that's testerkit-debug).
---

# Reading TesterKit data

The data already exists on disk. This skill covers the **stores, the model,
and every read surface** — models, CLI, Query API, MCP, UI — so a question
turns into the right access call.

## The one rule

**Never read `data/**/*.parquet` or `data/*/_index.*.duckdb` directly.** That
layout is internal and content-addressed — the fingerprint in an index
filename is a hash of the current schema, so it renames on any version bump and
a hand-rolled reader breaks silently on upgrade. Every question below has a
stable, purpose-built surface. If none exposes the shape you need, extend the
Query API — don't reach into the files.

## 1. The stores

TesterKit keeps four data stores under the project `data/` dir. All are derived
from the event log:

| Store | Holds | Read via |
|---|---|---|
| runs / measurements | tabular run → step → measurement records | `testerkit_runs`/`testerkit_steps`/`testerkit_history`; without the tools, CLI (`testerkit runs`/`show`/`steps`/`history`); in a script, the Query API |
| channels | streaming / waveform samples | `testerkit_channels`; without the tools, `testerkit channels <id>`; in a script, the `testerkit.channels` module; UI |
| files | blobs & growing artifacts (photos, logs, vendor captures) | `testerkit_files`; without the tools, `testerkit files`; in a script, the `testerkit.files` module; UI |
| events | the append-only log every store is derived from | `testerkit_events`/`testerkit_sessions`; without the tools, `testerkit events`/`sessions`; UI |

Each store can also be read over HTTP.

## 2. The model

A run carries its step tree; each step carries three role-tagged
`list<struct>` lanes — `inputs`, `outputs`, `measurements`. Reference a value
by **role + name**:

```python
from testerkit.queries import FieldRef
FieldRef.measurement("v_rail")    # a judged measurement (has a limit)
FieldRef.output("capture_length") # a recorded output reading
FieldRef.input("vin")             # a stimulus input
```

Only `measurements` carry limits; `inputs`/`outputs` are record-only. Full
shape: `reference/data-models` and `reference/run-file`.

## 3. CLI (tabular data)

```bash
testerkit runs --station-definition bench_01 --since 7d --json   # list / filter runs
testerkit runs --uut-serial-number 'A-1*'                # one unit's runs; * = any characters
testerkit runs --project-name power-board               # one project's runs, of a shared folder
testerkit runs --instrument-role dmm --instrument-serial-number SN123   # units this meter tested
testerkit show <run_id>                               # one run: outcome, steps, measurements
testerkit show <run_id> --json                        # machine-readable, on standard output
testerkit show <run_id> -f html                       # report file (also pdf|json|csv)
testerkit show <run_id> --env                          # captured environment snapshot
testerkit export <run_id> -f stdf -o exports/          # STDF and other event-shaped formats
testerkit sbom <run_id> -o sbom.json                   # CycloneDX 1.6
```

`show` takes a run ID, or the start of one. `export` also takes a session ID.

**Use the `testerkit_*` tools (section 7) when you have them. Without them, use these commands
with `--json`**, which stays stable across schema changes.

`testerkit show` prints measurements only; it doesn't list outputs or artifact URIs.

## 4. Query API (scripted)

```python
from testerkit.queries import RunsQuery, StepsQuery, MeasurementsQuery, FieldRef

with RunsQuery() as q:
    for r in q.list_recent(limit=20, outcome="failed"):
        print(r.uut_serial_number, r.station_hostname, r.outcome)
    q.get(run_id)                 # one run
    q.list_for_session(session_id)

with StepsQuery() as s:
    s.list_for_run(run_id)        # flat step list
    s.tree_for_run(run_id)        # nested step tree

with MeasurementsQuery() as m:
    m.parametric(y=FieldRef.measurement("v_rail"), x=FieldRef.input("vin"))
    m.histogram(field=FieldRef.output("capture_length"))
```

Opening a query class with no args reads the active project's data dir; always
close it (or use `with`). These are the same classes `testerkit serve` renders, so
anything scriptable here is clickable there. Computing yield/Ppk/Pareto/trend
over these rows is `testerkit-analysis`.

## 5. Channels & files readback

| Data | Surface |
|---|---|
| Channel, one-shot pull | `testerkit.channels.query(name, last_n=..., max_points=..., kind=...)` |
| Channel, live gauge/chart | `testerkit.channels.latest(name, cb)` / `.live(name, cb, max_hz=...)` |
| Channel, agent/remote | MCP `testerkit_channels(channel_id, session_id=, last_n=, max_points=, kind=)`; `kind` is `number`, `bool`, `text`, `list` or `dict` |
| Channel, human | `testerkit serve` → `/channels/<channel_id>` |
| Artifact catalog (metadata, not bytes) | MCP `testerkit_files(uri=, session_id=, run_id=)` |
| Artifact, human | `testerkit serve` → `/files` |

Filter artifact readback by `session_id`, not `run_id`, to catch every artifact
from a run — `observe`-routed blobs carry no `run_id`. Writing channels/files in
the first place is `testerkit-capture`.

## 6. Events

The event log is the source every other store derives from — read it for the
raw ordered stream, or when a projection looks wrong:

```
testerkit events --session-id <id> --event-type <type> --instrument-role <role> --since 1h --limit 50
testerkit sessions                        # session index
```

## 7. MCP read tools

Each is also a command of the same name with the same options: `testerkit_events` is
`testerkit events`. `--json` on these prints the object the tool returns.

| MCP tool | Mirrors |
|---|---|
| `testerkit_runs(action="list"\|"get", run_id=...)` | `testerkit runs` / `RunsQuery` |
| `testerkit_steps(run_id=..., action="list"\|"tree")` | `StepsQuery.list_for_run` / `.tree_for_run` |
| `testerkit_history(run_id=..., measurement_name=...)` | why a reading failed (`GET /api/runs/{run_id}/history`); see `testerkit-debug` |
| `testerkit_channels` / `testerkit_files` / `testerkit_events` / `testerkit_sessions` | channel / file / event / session reads |

## Deeper
Read the docs:
```bash
testerkit docs show data/data-stores
testerkit docs show reference/data-models
testerkit docs show reference/python-queries
testerkit docs show reference/run-file
testerkit docs show ai-agents/ask-about-results
testerkit docs show analysis/exports
```
Sibling skills: `testerkit-analysis` (compute a statistic over these records),
`testerkit-capture` (write channels/files in the first place), `testerkit-debug`
(why one run failed).
