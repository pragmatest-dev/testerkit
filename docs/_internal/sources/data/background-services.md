# data/background-services
Checked: 9edc7f8b
Code:
- src/testerkit/cli/daemon.py
- src/testerkit/data/_daemon_lifecycle.py
- src/testerkit/data/duckdb_manager.py
- src/testerkit/data/runs_duckdb_manager.py
- src/testerkit/data/channels/flight_manager.py
- src/testerkit/data/files/catalog_manager.py
- src/testerkit/data/_runs_duckdb_daemon.py
- src/testerkit/api/app.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/ui/pages/explore.py
Decisions: none; no recorded reason
Claims:
- "about five minutes": src/testerkit/data/_daemon_lifecycle.py, _IDLE_TIMEOUT, monitor_refs
- "replaces a service of the old one": src/testerkit/data/_daemon_lifecycle.py, acquire, _can_reuse
- "starts all of them and keeps them running": src/testerkit/api/app.py, warm_data_daemons
- "The files service is not in this list": src/testerkit/cli/daemon.py, _resolve_daemon_dirs
- "most recent date folders": src/testerkit/data/_runs_duckdb_daemon.py (scan watermark)
- "Check the data daemon": src/testerkit/ui/pages/explore.py
Runs:
- daemon status after pytest, during serve, after stop; daemon stop, stop runs, restart, restart runs
- daemon stop during a test that streams 3000 samples: the test passes with warnings, the run and all samples are saved, the first testerkit runs misses it and the next shows it
- services left alone after the last command: runs and files ended by themselves after about five minutes, events after the runs service had ended
