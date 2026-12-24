# Sessions as Observation Windows

A session is the window from connect to disconnect — the time a process is actively using instruments and logging data.

## What is a Session?

A session begins when a process calls `connect()` or a pytest run starts, and ends when the connection is released or the run ends. During a session, all events share the same `session_id`, making it easy to group and query related activity.

There's no sessions table. A session is simply every event that shares one `session_id` — TesterKit groups them when you query. It "begins" and "ends" because the first and last events (`SessionStarted` / `SessionEnded`) mark the boundaries.

The process that opened a session ends it. If that process dies without ending it, the session is closed for it once every process running it (the multi-site sites and `pytest-xdist` workers included) is dead and what they wrote has been read; its `SessionEnded` then carries `derived` and a reason. A running session is not closed however long it is quiet, so an operator prompt or a long soak can wait. A session run on another machine cannot be checked this way and is closed after `idle_lease_seconds` plus `abandon_grace_seconds` with no activity.

A session is not the same as a test run. A pytest run is one session with one test run. A multi-site launch is one session with several test runs, one per site. A script or notebook that calls `connect()` is a session with no test run (e.g., a calibration script or manual instrument exploration). Testing the same UUT again is a new pytest run and so a new session: look up a unit's history by its serial number, not by `session_id`.

## Session Metadata

`SessionStarted` (see [event-log](event-log.md) for the full event list) records who ran it, on which station, and how (pytest, Jupyter, a script). Per-run context (UUT, part, test phase, git, environment) lives on `RunStarted`, emitted once per test run within the session.

| Category | Fields |
|----------|--------|
| **Session** | `session_type` |
| **Station** | `station_definition`, `station_name`, `station_location`, `station_hostname` |
| **Process** | `pid`, `client` (pytest, jupyter, script name) |
| **Operator** | `operator_id`, `operator_name` |
| **Fixture / site** | `fixture_definition`, `site_count`, `site_names` |

`RunStarted` (emitted once per test run within a session) carries the per-run context:

| Category | Fields |
|----------|--------|
| **UUT** | `uut_serial_number`, `uut_part_number`, `uut_revision`, `uut_lot_number` |
| **Part** | `part_definition`, `part_name`, `part_revision` |
| **Station time** | `station_utc_offset_minutes`, `station_timezone` (the station's local-time offset from UTC, in minutes east, and its IANA zone name when the run started; see [Station time](#station-time) below) |
| **Site** | `site_index`, `site_name` |
| **Test context** | `fixture_definition`, `test_phase`, `project_name` |
| **Git** | `git_commit`, `git_branch`, `git_remote` |
| **Config** | `config_hash` (SHA-256 of the run's config manifest; see [Run config manifest](#run-config-manifest) below) |
| **Environment** | `environment_json` (Python version, testerkit version, top-level deps, lockfile hash) |
| **Variant** | `sequence_id`, `profile_id` |
| **Operator** | `operator_id`, `operator_name` |
| **Process** | `machine_id`, `pid`, `client` |
| **Station / fixture identity** | `station_serial_number`, `station_manufacturer`, `station_model`, `fixture_serial_number`, `fixture_manufacturer`, `fixture_model` |

Run-level `inputs` and `outputs` (written with `context.configure(..., level="run")` and `context.observe(..., level="run")`; see [Record run-level values](../../how-to/execution/test-context.md#record-run-level-values)) arrive on `RunEnded`.

### Run config manifest

Each run writes a small file, `run_config.json`, beside the run (a run file in the file store, tagged with the run's `run_id`). It records the configuration the run used:

- **Sections**: the `testerkit.yaml` settings, the profile, the station, part, fixture, instrument definitions and sequence the run used. Each has a name, a path, a source and the SHA-256 of its content.
- **Source**: `committed` when the file's content is the one at git `HEAD`, `modified` when it differs or is not in git, `inline` for content given by the run itself, and `unknown` when git is unavailable.
- **Launch environment**: the value of each of these environment variables that is set: `TESTERKIT_AUTO_CONFIRM`, `TESTERKIT_FIXTURE_SERIAL`, `TESTERKIT_MOCK_INSTRUMENTS`, `TESTERKIT_TEST_PHASE`, `TESTERKIT_TEST_PROFILE`, `TESTERKIT_UUT_PART_NUMBER` and `TESTERKIT_UUT_REVISION`. No other environment variable is recorded, and never `TESTERKIT_TOKEN`.
- **Overrides**: the config-choosing flags given at launch (`--station`, `--part`, `--test-profile`, `--test-phase` and so on).
- **Phase decision**: the requested phase and the phase the run is recorded in. They differ for a rehearsal (`--rehearse`), which is recorded as `development`. The settings of every phase, defaults included, are in the `testerkit.yaml` section.
- **Derived from**: the run this one was derived from, empty until a run can be started from another run's config.

Secrets are redacted before anything is hashed or stored, in sections, launch environment and overrides alike. The full pass covers recorded environment values and the free-form values `params`, `mock_config`, `connections` and `auto_answers`: a key named `password`, `passwd`, `pwd`, `passphrase`, `token`, `secret`, `api_key`, `access_key`, `private_key`, `credential(s)` or `auth` keeps its key and its value becomes `[redacted]`; so does any string containing a bearer token, an `Authorization: Basic` header, a GitHub token (`ghp_`, `gho_`, `github_pat_`), a JWT or a PEM private key. The user and password of a URL anywhere in a section (an instrument's `resource_name`, a server URL) become `REDACTED:REDACTED`. Names you chose (steps, limits, test paths, sections) are never redacted, so a change to them changes the hash. Because the hash is taken after redaction, two runs that differ only in a secret have the same `config_hash`. The cost: a redacted section's hash differs from its committed file, and regenerating the file from the record gives `[redacted]` where the secret was.

Each section's content is also kept, once per hash, under `<data_dir>/files/_sections/<first two characters of the hash>/<hash>.json`, so equal config is stored once however many runs used it.

The run row's `config_hash` is the SHA-256 of that manifest, so two runs with the same config have the same hash. It is empty on runs written before the manifest existed.

## Station time

A run's *station day* is the date of its start time in station-local time, so a run that crosses local midnight stays on the day it started. `station_utc_offset_minutes` decides it: local time = UTC + offset, so Los Angeles in summer is `-420` and Nepal is `+345`. `station_timezone` is only a label for the day.

- **Per run, not per session.** The offset is recorded on each `RunStarted` because a long session can cross a daylight-saving change. `SessionStarted` carries neither field, so a session with no runs has no station day.
- **Source.** TesterKit reads the machine's clock and zone. The station YAML `timezone:` setting overrides both; set it on a CI runner or container whose clock is on UTC.
- **Empty values.** On runs recorded before these fields existed, both are empty and the run counts on its UTC date. `station_timezone` can also be empty while the offset is set, when the machine's zone name can't be determined.
- **Forward only.** Setting or changing `timezone:` affects runs that start afterward; recorded runs keep their offset and day.

See [station days](../../reference/operator-ui/measurements.md#station-days), the [station YAML reference](../../reference/configuration.md#station--stationsidyaml), [Configuring stations](../../how-to/configuration/configuring-stations.md) and the [parquet schema](../../reference/data/parquet-schema.md).

Config files (station, fixture, part spec) are tracked via git — the `git_commit` field on each `RunStarted` identifies the exact code and config state.

## Why Sessions Exist

Sessions solve three problems:

1. **Grouping related events** — All sites of a multi-site launch share a session, and so does everything a script does with the bench between connect and disconnect. You can query "everything that happened while bench-7 was connected" without knowing individual run IDs.

2. **Live monitoring** — The operator UI subscribes to events by `session_id` to show real-time progress. The session boundary tells the UI when to start and stop monitoring.

3. **Resource coordination** — Sessions track which instruments are in use, enabling per-resource locking. Two scripts can use different instruments on the same station simultaneously.

## The `connect()` API

```python
from testerkit import connect

# Using a `with` block (scripts, notebooks)
with connect("cell-7", mock=True) as station:
    dmm = station.instrument("dmm")
    v = dmm.measure_voltage()
    # All interactions logged with this session's ID

# Explicit start/stop (UI, long-running processes)
station = connect("cell-7")
station.start()
dmm = station.instrument("dmm")
# ... work ...
station.stop()
```

`connect()` starts a session that:
- gets a new `session_id`
- emits `SessionStarted` with full context
- locks each instrument it uses, so two scripts can share a station
- emits `SessionEnded` when it closes

## See also
- [Event Log Architecture](event-log.md) — How events are stored and queried
- [Data stores](data-stores.md) — where the events behind a session are stored
- [connect() reference](../../reference/runtime/connect.md) — full API surface
- [Managing Sessions Guide](../../how-to/execution/managing-sessions.md) — Practical session management
