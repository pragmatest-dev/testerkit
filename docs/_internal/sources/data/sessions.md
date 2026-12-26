# data/sessions
Checked: 67b1c66c
Code:
- examples/12-parallel-sites/fixtures/dual_site_bench.yaml
- examples/12-parallel-sites/sequences/dual_rail.yaml
- examples/12-parallel-sites/tests/test_dual_rail.py
- src/testerkit/execution/session_scope.py
- src/testerkit/execution/site_runner.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/pytest_plugin/helpers.py
- src/testerkit/connect.py
- src/testerkit/data/events.py
- src/testerkit/data/event_store.py
- src/testerkit/data/schemas.py
- src/testerkit/data/channels/models.py
- src/testerkit/data/files/store.py
- src/testerkit/files.py
- src/testerkit/analysis/runs_query.py
- src/testerkit/ui/shared/services.py
- src/testerkit/ui/pages/results/detail.py
Decisions: Y218 (84), (97) (the sites of a launch share its session). No recorded reason for sessions.
Claims:
- "the period from when a program starts using TesterKit until it finishes": src/testerkit/pytest_plugin/hooks.py, _open_session_for_pytest and pytest_sessionfinish; src/testerkit/connect.py, StationConnection.start and stop
- "which program started it and on which computer", "the station": src/testerkit/data/events.py, SessionStarted (client, station_hostname, station_definition)
- "TesterKit creates the IDs": src/testerkit/pytest_plugin/hooks.py, _open_session_for_pytest
- "a session without a run": src/testerkit/pytest_plugin/hooks.py, pytest_sessionstart (the session opens before tests are selected and the phase rules are applied); src/testerkit/connect.py, StationConnection
- "gives each process that runs tests a session and a run of its own", "the `pytest` you started has a session without a run": src/testerkit/pytest_plugin/helpers.py, is_xdist_worker_of_launched_session; src/testerkit/pytest_plugin/hooks.py, pytest_sessionstart
- "ends when that connection is closed", "gives it the instruments of a station": src/testerkit/connect.py, connect, StationConnection.stop
- "Each site runs pytest in a process of its own, and these processes share the TesterKit session": src/testerkit/execution/site_runner.py, SiteRunner, orchestrator_session_id
- "The session has no outcome": src/testerkit/data/events.py, SessionStarted, SessionEnded
- "uses the session to list the other sites": src/testerkit/ui/shared/services.py, get_launch_runs; src/testerkit/analysis/runs_query.py, RunsQuery.list_for_session; src/testerkit/ui/pages/results/detail.py, _render_site_filter
- "Runs, beside the run ID": src/testerkit/data/schemas.py, RUN_ROW_SCHEMA
- "have the run ID too", "have only the session ID": src/testerkit/data/events.py, EventBase, SessionStarted._reject_run_id
- "A run gives you its session ID when you read it from Python": src/testerkit/analysis/runs_query.py, RunRow.session_id
- "with the session ID and the name of the site": src/testerkit/data/channels/models.py, ChannelDescriptor; src/testerkit/pytest_plugin/helpers.py, stream_site
- "A file saved with `testerkit.files` during a test has the run ID too": src/testerkit/files.py, _resolve_event_log_and_run_id; "For one saved with `observe`, the run holds the link": src/testerkit/execution/harness.py, Context.observe (gives FileStore.write no run ID)
- "read the events of all its runs together": src/testerkit/data/event_store.py, EventStore.events
- "one execution of pytest", "kept until pytest ends": https://docs.pytest.org/en/stable/how-to/fixtures.html, fixture scopes (opened 2026-12-25)
Runs:
- pytest --uut-serials left=SN-A,right=SN-B (copy of examples/12-parallel-sites, with --uut-serials taken out of addopts, #117): 2 sites passed; one session ID, two runs; the tree on the page
- EventStore.sessions, EventStore.events and RunsQuery.list_for_session in that project: the session's start, its end after both runs, and which events have a run ID
- the page of the run of SN-A in a browser: the sites left and right with serial number and outcome, left chosen
- the same project with a reading outside the limit at the left site: SN-A failed, SN-B passed, one session
- the same with a scope="session" fixture that writes its process ID: two lines, one for each site
- pytest --uut-serial=SN001 twice (copy of examples/04-sequence): two sessions, one run each, a retried step in each
- the same with --test-phase production, refused because of simulated instruments and uncommitted files: a session with no run
- the same with -n 2 --no-sequence: three sessions, two runs
- the same with --no-sequence -k nothing_matches (accuracy review): a session with no run
- testerkit.connect in a script: a session with no run
- a test that saves files with observe, files.write and files.stream (copy of examples/10-artifacts-and-byte-streams): run_id in the .meta.json files is empty for observe and set for the others
