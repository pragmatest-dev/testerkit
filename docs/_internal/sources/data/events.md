# data/events
Checked: 9ca1bf40
Code:
- src/testerkit/data/events.py
- src/testerkit/data/event_log.py
- src/testerkit/data/event_store.py
- src/testerkit/data/_runs_duckdb_daemon.py
- src/testerkit/instruments/observer.py
- src/testerkit/instruments/pool.py
- src/testerkit/instruments/route_manager.py
- src/testerkit/execution/site_runner.py
- src/testerkit/execution/prompt_events.py
- examples/08-waveform-evidence
Decisions: project record: events are the source of truth for runs. No decision row.
Claims:
- the group table: src/testerkit/data/events.py (event_type of each class); groups whose events nothing creates (sync) are left out; the warnings section: src/testerkit/pytest_plugin/saved_warnings.py
- "recorded once for each signal in a session": src/testerkit/data/channels/store.py, ChannelStarted emission
- "writes the run file and records run.materialized": src/testerkit/data/_runs_duckdb_daemon.py, _materialize_and_emit
- "Some have only the session ID": src/testerkit/data/events.py, SessionStarted._reject_run_id; src/testerkit/instruments/observer.py, set
Runs:
- pytest --uut-serial SN001 (copy of examples/08-waveform-evidence), EventStore.events(session_id=...): the event table
- the same for examples/10-artifacts-and-byte-streams: instrument.set and fixture.instrument_connected without a run ID
- scripts/live_dmm_monitor.py (examples/09-instrument-streaming): events of a session without a run
