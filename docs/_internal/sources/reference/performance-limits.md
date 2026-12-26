# reference/performance-limits
Checked: d3a8a21b
Code:
- src/testerkit/data/event_log.py
- src/testerkit/data/_ipc_writer.py
- src/testerkit/data/_duckdb_flight_server.py
- src/testerkit/models/data_options.py
- src/testerkit/benchmark/
- docs/deployment/benchmark.md (the report)
Decisions: none
Claims:
- 50 events: event_log.py, _DEFAULT_FLUSH_THRESHOLD; 1 second: _ipc_writer.py
- 100 samples, 20,000 samples: models/data_options.py, ChannelOptions
- contents of the example runs: benchmark/scenario.py
Runs (one project: the 07-profiles example with a sequence of a sweep, a retry and simulated instruments):
- none; the speeds are those of the report on the benchmark page
