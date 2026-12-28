# sequences/setup-and-cleanup
Checked: c6194c1e
Code:
- src/testerkit/models/sequence.py
- src/testerkit/pytest_plugin/sequence_cleanup.py
- src/testerkit/pytest_plugin/sequence_levels.py
- src/testerkit/pytest_plugin/stop_signals.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/analysis/steps_query.py
Decisions: Y218 (185), Y238, Y259
Claims:
- order of the lists, step_section: src/testerkit/models/sequence.py, SequenceConfig.all_steps, Section; src/testerkit/analysis/steps_query.py, list_for_run
- setup and cleanup in a narrowed run: src/testerkit/pytest_plugin/sequence_levels.py, with_support
- a broken setup step: src/testerkit/pytest_plugin/sequence_cleanup.py, SequenceCleanup.setup_reason, note_failure
- "Once a step of the sequence has started": src/testerkit/pytest_plugin/sequence_cleanup.py, SequenceCleanup.exempt; tests/test_execution/test_sequence_cleanup.py, test_a_stop_before_the_first_step_starts_runs_no_cleanup
- "Pressing Ctrl-C again doesn't skip cleanup", -x, a stop at a prompt, pytest.exit(): tests/test_execution/test_sequence_cleanup.py
- requires and stop refused in cleanup: src/testerkit/models/sequence.py, _check_cleanup_steps
- Ctrl-\ ends the run: src/testerkit/pytest_plugin/stop_signals.py, skip_cleanup
Runs (the project of sequences/called-sequences):
- testerkit show of a sequence with setup: and steps: prints [setup] and [main]
- the page's sequence, with a multimeter that raises OSError, and with power_off in steps: the outputs on the page
- the lists in another order in the file: they run in the same order
- setup steps that errored, also with on_error continue: the rest skipped, cleanup ran
- cleanup steps that errored and failed: the others ran, the run errored, the warning
- SIGINT, SIGTERM, SIGHUP during a step: power_off ran; SIGQUIT, SIGKILL, --stepwise: it did not
- -k with one step: setup and cleanup ran
- a sequence's limit never cuts off a cleanup step: tests/test_execution/test_sequence_time_limit.py, test_cleanup_is_never_cut_off
- skip: true on power_off: skipped
- a function-scoped fixture used by two steps: on and off for each step
Runs after the reading review (daebbc7a, one simulated project for all pages):
- the sequence is power_board; an errored rail_3v3, with power_off in cleanup and in steps; a cleanup step that errors; requires in cleanup
Open issues that change this page: #220 (main: is refused today); a limit at the top of a sequence cuts off cleanup steps (known fault)
