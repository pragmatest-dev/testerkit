# data/data-stores
Checked: 9edc7f8b
Code:
- src/testerkit/data/event_log.py
- src/testerkit/data/_ipc_writer.py
- src/testerkit/data/_runs_duckdb_daemon.py
- src/testerkit/data/_accumulator_pool.py
- src/testerkit/data/_session_reaper.py
- src/testerkit/data/backends/parquet.py
- src/testerkit/data/files/store.py
- src/testerkit/data/files/streaming.py
- src/testerkit/data/ref.py
- src/testerkit/execution/harness.py
- src/testerkit/instruments/observer.py
- src/testerkit/models/data_options.py
- examples/10-artifacts-and-byte-streams
Decisions: none (no recorded reason for the stores and their formats; asked of the owner)
Claims:
- the table of stores: src/testerkit/execution/harness.py, Context.observe; src/testerkit/data/ref.py, classify_value; src/testerkit/instruments/observer.py, _store_value; src/testerkit/files.py, stream
- "Data is filed by date, in UTC": src/testerkit/data/event_log.py, EventLog.__init__; the run on 25 December local time, filed under 2026-12-26
- "The file is written when the run ends", "made from the events of the run": src/testerkit/data/_runs_duckdb_daemon.py, _materialize_and_emit
- "the last ones, which were not on disk yet": src/testerkit/data/_ipc_writer.py (buffered rows)
- "ends the run with the outcome `aborted`", "until 15 minutes": src/testerkit/data/_runs_duckdb_daemon.py, _sweep_once, _classify_orphan; src/testerkit/data/_accumulator_pool.py, open_runs, mark_session_ended; src/testerkit/models/data_options.py, RUN_ORPHAN_TIMEOUT_SECONDS
- "only while the operator UI is open or another test is running", "`testerkit runs` can leave the run out": src/testerkit/data/_runs_duckdb_daemon.py, _attach_loop (waits for the events service, never starts it), _sweep_loop; src/testerkit/api/app.py (the screens start the events service); src/testerkit/data/_daemon_lifecycle.py, monitor_refs
Runs:
- pytest --uut-serial SN001 (copy of examples/10-artifacts-and-byte-streams): the folders on the page
- a copy of that example with a test that records a measurement, a channel, a file and a growing file at two values, then killed with kill -9 (twice): the crash table; testerkit runs shows RUNNING. Opened again after 15 minutes, testerkit runs alone does not list the run (both times); after a read of the events (first time) it is listed and then aborted within 30 seconds, with the measurements taken before the kill; the growing file is missing from testerkit_files
